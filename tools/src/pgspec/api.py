"""The control-API contract, `api/control-api.openapi.yaml`, and the http cases against it.

`pgspec api` lints the contract and checks every http case of the suite against it:

- the contract is OpenAPI 3.1.1, by the structural validation of `openapi-spec-validator`,
  run with a resolver that reads the files of this repository and nothing else;
- every `$ref` and `$dynamicRef` of the contract resolves to a place inside the specification,
  and the contract uses no `webhooks`, `callbacks`, `$id` or path item the lint cannot follow;
- the rules of this repository on top: every operation has an `operationId`, a success
  response and an error response; every error response carries the error body; every
  operation that changes state takes the idempotency key; every list takes the cursor and
  the limit; every component schema, property and parameter is described, and every
  object schema, wherever it is written, states `additionalProperties`;
- every request of an http case matches an operation, its parameters and its body validate
  against the contract, and every expected response is one the operation declares, with a
  body that validates against it.

Nothing is fetched from the network: a reference that leaves the specification is a
finding, never a download.
"""

from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast
from urllib.parse import unquote, urldefrag, urljoin, urlsplit

from jsonschema.exceptions import ValidationError
from referencing import Registry, Resource
from referencing._core import Resolver
from referencing.exceptions import Unresolvable
from referencing.jsonschema import DRAFT202012, Schema, SchemaRegistry

from pgspec.config import CASE_SUITE_ROOT, SPEC_BASE_URI
from pgspec.documents import DocumentError, JsonValue, load_document, pointer_of
from pgspec.findings import Code, Finding
from pgspec.schemas import ExactValidator, SchemaSet, normalise_schema, validation_errors

CONTRACT_PATH = "api/control-api.openapi.yaml"
# The registry of diagnostic codes: it gives the status, and where it is fixed the pointer, of
# every code of the control API, as the catalogue in api/README.md does.
REGISTRY_PATH = "schemas/common/diagnostic-codes.json"
API_AREA = "PGA"
CONTRACT_URI = SPEC_BASE_URI + CONTRACT_PATH
# The schema of an event of the history, which the events of a stream are validated against.
EVENT_SCHEMA_PATH = "schemas/semantics/event.schema.json"
EVENT_SCHEMA_URI = SPEC_BASE_URI + EVENT_SCHEMA_PATH
OPENAPI_VERSION = "3.1.1"
HTTP_CASES = CASE_SUITE_ROOT + "/http/"
# The independent expectations for the http cases: self-tests that are not synthetic, and
# are checked against the contract as the http cases of the suite are.
INDEPENDENT_HTTP = "conformance/selftest/http/independent/"
# The independent scenarios of evaluation and rollouts, some of which are http sequences.
INDEPENDENT_ROLLOUTS = "conformance/selftest/eval/independent/"
# The keywords whose value is a reference that the lint follows and checks.
REFERENCE_KEYWORDS = ("$ref", "$dynamicRef")
METHODS = ("get", "put", "post", "delete", "patch", "head", "options", "trace")
JSON_MEDIA = "application/json"
ERRORS_REF = "#/components/schemas/Errors"
IDEMPOTENCY_REF = "#/components/parameters/IdempotencyKey"
CURSOR_REF = "#/components/parameters/Cursor"
LIMIT_REF = "#/components/parameters/Limit"
# The component schemas of a page of a list end in this word.
PAGE_SUFFIX = "Page"


@dataclass(frozen=True)
class Operation:
    """One operation of the contract."""

    operation_id: str
    method: str
    template: str
    document: dict[str, JsonValue]
    parameters: tuple[dict[str, JsonValue], ...]
    # The path item the operation belongs to, after its `$ref` is followed, and where it is.
    item: dict[str, JsonValue] = field(default_factory=dict[str, JsonValue])
    item_pointer: str = ""
    # The pointer of the schema of each of `parameters`, in the same order, where the
    # parameter is written after its `$ref` is followed.
    parameter_schemas: tuple[str, ...] = ()

    @property
    def pointer(self) -> str:
        """The JSON pointer of the operation in the contract."""
        return f"{self.base}/{self.method}"

    @property
    def base(self) -> str:
        """The JSON pointer of the path item of the operation in the contract."""
        return self.item_pointer or pointer_of(["paths", self.template])

    def segments(self) -> list[str]:
        """The segments of the path template."""
        return self.template.strip("/").split("/") if self.template != "/" else []


@dataclass
class Contract:
    """The parsed contract, its operations and what validating against it needs."""

    document: dict[str, JsonValue]
    operations: list[Operation]
    schemas: SchemaSet | None = None
    _registry: SchemaRegistry | None = None
    # The entries of the codes of the control API in the registry of diagnostic codes.
    codes: dict[str, dict[str, JsonValue]] = field(default_factory=dict[str, dict[str, JsonValue]])
    # The severity of every code of the registry, of every area: the catalogue an expected
    # diagnostic of an http case is checked against.
    severities: dict[str, str] = field(default_factory=dict[str, str])

    def code_status(self, code: str) -> tuple[int | None, str | None]:
        """The status a code of the control API is answered with, and its fixed pointer."""
        entry = self.codes.get(code, {})
        status, pointer = entry.get("status"), entry.get("pointer")
        return (
            status if isinstance(status, int) else None,
            pointer if isinstance(pointer, str) else None,
        )

    def match(self, method: str, path: str) -> Operation | None:
        """Return the operation a request of ``method`` to ``path`` addresses.

        A path that is not relative to the base URL of the host, by `request_segments`,
        addresses no operation.
        """
        segments = request_segments(path)
        if segments is None:
            return None
        for operation in self.operations:
            if operation.method != method.lower():
                continue
            template = operation.segments()
            if len(template) != len(segments):
                continue
            if all(
                part == given or (part.startswith("{") and part.endswith("}") and given)
                for part, given in zip(template, segments, strict=True)
            ):
                return operation
        return None

    def errors(self, pointer: str, instance: JsonValue) -> list[str]:
        """Validate ``instance`` against the schema at ``pointer`` of the contract."""
        return self._worst(self._violations(CONTRACT_URI + "#" + pointer, instance))

    def event_errors(self, event_type: str, instance: JsonValue) -> list[str]:
        """Validate ``instance`` against the schema of an event of the type ``event_type``."""
        uri = f"{EVENT_SCHEMA_URI}#/$defs/{event_type}"
        return self._worst(self._violations(uri, instance))

    def event_types(self) -> set[str]:
        """The types of the events of the history: the names of the definitions of its schema."""
        schema = self.schemas.schemas.get(EVENT_SCHEMA_PATH) if self.schemas else None
        definitions = schema.get("$defs") if isinstance(schema, dict) else None
        return set(definitions) if isinstance(definitions, dict) else set()

    @staticmethod
    def _worst(found: list[ValidationError] | str) -> list[str]:
        """The one violation to report: the outermost, or why nothing could be validated."""
        if isinstance(found, str):
            return [found]
        if not found:
            return []
        worst = min(found, key=lambda error: (len(error.absolute_path), error.message))
        parts = list(worst.absolute_path)
        return [f"{worst.message} (at {pointer_of(parts)!r})"]

    def problems(
        self, pointer: str, instance: JsonValue
    ) -> list[tuple[tuple[str | int, ...], str]]:
        """Every violation of the schema at ``pointer`` by ``instance``, with its place in it."""
        found = self._violations(CONTRACT_URI + "#" + pointer, instance)
        if isinstance(found, str):
            return [((), found)]
        return sorted(
            {(tuple(error.absolute_path), error.message) for error in found},
            key=lambda item: (len(item[0]), [str(part) for part in item[0]], item[1]),
        )

    def _violations(self, uri: str, instance: JsonValue) -> list[ValidationError] | str:
        """The errors of validating ``instance`` against the schema at ``uri``, or why it
        cannot be validated."""
        if self.schemas is None:
            return "the contract cannot be validated against"
        if self._registry is None:
            resource = Resource.from_contents(
                _normalised(self.document), default_specification=DRAFT202012
            )
            self._registry = self.schemas.registry.with_resource(CONTRACT_URI, resource)
        validator = ExactValidator(
            {"$ref": uri},
            registry=self._registry,
            format_checker=ExactValidator.FORMAT_CHECKER,
        )
        try:
            return validation_errors(validator, instance)
        except Unresolvable as error:
            return f"unresolvable reference: {error}"


def schema_problems(schema: JsonValue) -> list[str]:
    """Why ``schema`` is not a JSON Schema 2020-12 object, or nothing when it is one."""
    if not isinstance(schema, dict):
        return ["the schema is not an object"]
    meta = ExactValidator(ExactValidator.META_SCHEMA, registry=Registry())
    return [
        f"not a JSON Schema 2020-12: {error.message}"
        for error in validation_errors(meta, schema)[:1]
    ]


def dangling_references(schema: dict[str, JsonValue]) -> list[str]:
    """Every reference at a schema position that does not resolve to a schema inside ``schema``.

    The walk visits the places the dialect reads as schemas (`properties`, `items`, `$defs`
    and the others), not values such as `const` or `enum`. Every `$ref` and `$dynamicRef`
    met is looked up against the schema alone, whether or not validating an instance would
    follow it: a reference on a branch that an instance does not take, or under a property
    it leaves out, is looked up as well. A reference is looked up and never followed, and a
    schema of the data is a tree (a document holds no node that contains itself), so a cycle
    of references, such as a recursive definition, cannot make the walk loop. The schema
    must be a JSON Schema 2020-12 (`schema_problems` finds nothing).
    """
    root: Resource[Schema] = Resource.from_contents(
        normalise_schema(schema), default_specification=DRAFT202012
    )
    base = root.id() or ""
    registry: SchemaRegistry = Registry[Schema]().with_resource(base, root).crawl()
    dangling: list[str] = []

    def walk(contents: Schema, outer: Resolver[Schema]) -> None:
        if not isinstance(contents, Mapping):
            return  # a boolean schema holds no reference
        resource = DRAFT202012.create_resource(contents)
        inner = outer.in_subresource(resource)
        for keyword in ("$ref", "$dynamicRef"):
            if keyword not in contents:
                continue
            # A string: the meta-schema has checked the schema before.
            written = str(contents[keyword])
            try:
                target: object = inner.lookup(written).contents
            except (Unresolvable, ValueError):
                dangling.append(written)
                continue
            if not isinstance(target, bool) and schema_problems(cast("JsonValue", target)):
                dangling.append(written)
        for sub in resource.subresources():
            walk(sub.contents, inner)

    walk(root.contents, registry.resolver(base))
    return dangling


def standalone_schema_problems(schema: JsonValue) -> list[str]:
    """Why ``schema`` cannot be used as a schema that stands alone, such as a `schema`
    matcher: it is not a JSON Schema 2020-12, or a reference of it, reached or not by any
    instance, resolves to no schema inside it. Nothing when it can be used."""
    problems = schema_problems(schema)
    if problems or not isinstance(schema, dict):
        return problems
    return [
        f"a schema whose reference {written!r} resolves to no schema inside it"
        for written in dangling_references(schema)
    ]


def schema_errors(schema: JsonValue, instance: JsonValue) -> list[str]:
    """Validate ``instance`` against a schema that a case writes, such as a `schema` matcher.

    The schema stands alone: a reference to anything but a schema inside it is an error,
    whether or not validating ``instance`` reaches it, as is a schema that is not valid JSON
    Schema 2020-12.
    """
    problems = standalone_schema_problems(schema)
    if problems or not isinstance(schema, dict):
        return problems
    validator = ExactValidator(
        normalise_schema(schema), registry=Registry(), format_checker=ExactValidator.FORMAT_CHECKER
    )
    try:
        found = validation_errors(validator, instance)
    except Unresolvable as error:
        return [f"unresolvable reference: {error}"]
    except RecursionError:
        return ["the references of the schema never end"]
    if not found:
        return []
    worst = min(found, key=lambda error: (len(error.absolute_path), error.message))
    return [f"{worst.message} (at {pointer_of(list(worst.absolute_path))!r})"]


def request_segments(target: str) -> list[str] | None:
    """The segments of the path of a request, or ``None`` when it addresses no operation.

    The path of a request is relative to the base URL of the host: it has no scheme and no
    authority, so `//other/runs` names another host and not `/runs`; and its segments are
    kept as they are written, so an empty segment, as in `/runs/` or `/a//b`, is never
    dropped to make the path match a template.
    """
    split = urlsplit(target)
    if split.scheme or split.netloc or not split.path.startswith("/"):
        return None
    segments = split.path[1:].split("/")
    return None if "" in segments else segments


def _mapping(value: JsonValue) -> dict[str, JsonValue]:
    """Return ``value`` when it is an object, and the empty object otherwise."""
    return value if isinstance(value, dict) else {}


def _normalised(document: dict[str, JsonValue]) -> dict[str, JsonValue]:
    """Return the contract with its component schemas prepared as the checker's schemas are."""
    components = document.get("components")
    schemas = components.get("schemas") if isinstance(components, dict) else None
    if not isinstance(components, dict) or not isinstance(schemas, dict):
        return document
    prepared = {
        name: normalise_schema(schema) if isinstance(schema, dict) else schema
        for name, schema in schemas.items()
    }
    return {**document, "components": {**components, "schemas": prepared}}


@dataclass
class ApiReport:
    """The findings of `pgspec api` and what it counted."""

    findings: list[Finding] = field(default_factory=list[Finding])
    operations: int = 0
    codes: int = 0
    cases: int = 0
    requests: int = 0
    independent: int = 0
    independent_requests: int = 0
    fixed_runs: int = 0

    def summary(self) -> str:
        """Return the one-line summary of counts."""
        return (
            f"{len(set(self.findings))} findings; {self.operations} operations, "
            f"{self.codes} codes of the control API with a status, "
            f"{self.requests} requests of {self.cases} http cases, "
            f"{self.fixed_runs} of them with the identifier of their run fixed, "
            f"{self.independent_requests} requests of {self.independent} independent sequences"
        )


# --------------------------------------------------------------------------- the contract


def _walk(
    node: JsonValue, path: tuple[str | int, ...] = ()
) -> Iterator[tuple[tuple[str | int, ...], JsonValue]]:
    yield path, node
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _walk(value, (*path, key))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from _walk(value, (*path, index))


def _resolve_pointer(document: JsonValue, fragment: str) -> bool:
    node = document
    if not fragment:
        return True
    if not fragment.startswith("/"):
        return False
    for token in fragment[1:].split("/"):
        key = unquote(token).replace("~1", "/").replace("~0", "~")
        if isinstance(node, dict) and key in node:
            node = node[key]
        elif isinstance(node, list) and key.isdigit() and int(key) < len(node):
            node = node[int(key)]
        else:
            return False
    return True


def _reference_findings(root: Path, document: dict[str, JsonValue]) -> list[Finding]:
    """Report every `$ref` or `$dynamicRef` of the contract that does not lead into the
    specification."""
    findings: list[Finding] = []
    loaded: dict[str, JsonValue | None] = {CONTRACT_PATH: document}
    for path, node in _walk(document):
        keyword = path[-1] if path else None
        if keyword not in REFERENCE_KEYWORDS or not isinstance(node, str):
            continue
        if len(path) >= 2 and path[-2] == "properties":
            continue
        target, fragment = urldefrag(urljoin(CONTRACT_URI, node))
        problem: str | None = None
        if not target.startswith(SPEC_BASE_URI):
            problem = "leads outside the specification"
        else:
            relative = target[len(SPEC_BASE_URI) :]
            if relative not in loaded:
                try:
                    loaded[relative] = (
                        load_document(root / relative) if (root / relative).is_file() else None
                    )
                except DocumentError:
                    loaded[relative] = None
            content = loaded[relative]
            if content is None:
                problem = f"names {relative}, which is not a readable file of the specification"
            elif not _resolve_pointer(content, fragment):
                problem = f"names #{fragment}, which does not exist in {relative}"
        if problem is not None:
            findings.append(
                Finding(
                    CONTRACT_PATH,
                    Code.API_REFERENCE_UNRESOLVED,
                    f"`{keyword}` {node!r} {problem}",
                    pointer=pointer_of(list(path)),
                )
            )
    return findings


def _reader(root: Path) -> Callable[[str], object]:
    """Return a resolver handler that reads the files of the specification at ``root`` only."""

    def read(uri: str) -> object:
        target = urldefrag(uri)[0]
        if not target.startswith(SPEC_BASE_URI):
            raise ValueError(f"{uri} lies outside the specification")
        return load_document(root / target[len(SPEC_BASE_URI) :])

    return read


def _structural_findings(root: Path, document: dict[str, JsonValue]) -> list[Finding]:
    """Validate the contract as an OpenAPI 3.1 document."""
    findings: list[Finding] = []
    if document.get("openapi") != OPENAPI_VERSION:
        message = f"`openapi` is {document.get('openapi')!r}, not {OPENAPI_VERSION!r}"
        findings.append(Finding(CONTRACT_PATH, Code.API_NOT_OPENAPI, message, pointer="/openapi"))
    # Imported here: the library loads modules of the network, which nothing else of the
    # checker needs; it never uses them, because every reference is read by `_reader`.
    from openapi_spec_validator.validation.validators import (  # noqa: PLC0415
        OpenAPIV31SpecValidator,
    )

    read = _reader(root)

    class Validator(OpenAPIV31SpecValidator):
        """The OpenAPI 3.1 validator, reading referenced files from this repository only."""

        # A library boundary: the stubs of the library type the handlers as a mapping of its
        # own, which a mapping from schemes to a reading function satisfies at run time.
        resolver_handlers = cast(
            "Any", {"<all_urls>": read, "http": read, "https": read, "file": read}
        )

    errors: list[ValidationError] = []
    try:
        # A library boundary: the validator types a specification as its own mapping, which
        # the parsed contract, an object of JSON data, is.
        errors = list(Validator(cast("Any", document), base_uri=CONTRACT_URI).iter_errors())
    except Exception as failure:
        detail = " ".join(f"{type(failure).__name__}: {failure}".split())[:300]
        findings.append(
            Finding(CONTRACT_PATH, Code.API_NOT_OPENAPI, f"cannot be validated: {detail}")
        )
    for error in errors:
        where = pointer_of([str(part) for part in error.absolute_path])
        message = " ".join(str(error.message).split())[:300]
        findings.append(
            Finding(
                CONTRACT_PATH,
                Code.API_NOT_OPENAPI,
                f"not valid OpenAPI 3.1: {message}",
                pointer=where,
            )
        )
    return findings


def _component(document: dict[str, JsonValue], reference: JsonValue) -> JsonValue:
    """Return what a local `$ref` names, or ``None``."""
    if not isinstance(reference, str) or not reference.startswith("#/"):
        return None
    node: JsonValue = document
    for token in reference[2:].split("/"):
        key = token.replace("~1", "/").replace("~0", "~")
        if not isinstance(node, dict) or key not in node:
            return None
        node = node[key]
    return node


def dereferenced(document: dict[str, JsonValue], node: JsonValue) -> JsonValue:
    seen = 0
    while isinstance(node, dict) and "$ref" in node and seen < 10:
        node = _component(document, node["$ref"])
        seen += 1
    return node


# The members a path item that is a `$ref` may have beside it: they describe, and add nothing.
_BESIDE_A_REFERENCE = frozenset({"$ref", "summary", "description"})


def path_items(document: dict[str, JsonValue]) -> list[tuple[str, str, dict[str, JsonValue]]]:
    """Every path item of `paths`, with its `$ref` followed: template, pointer and item."""
    paths = document.get("paths")
    found: list[tuple[str, str, dict[str, JsonValue]]] = []
    for template, written in _mapping(paths).items():
        if not isinstance(written, dict):
            continue
        pointer, item = pointer_of(["paths", template]), written
        seen = 0
        while "$ref" in item and seen < 10:
            reference = item["$ref"]
            target = _component(document, reference)
            if not isinstance(target, dict) or not isinstance(reference, str):
                break
            pointer, item = reference[1:], target
            seen += 1
        found.append((template, pointer, item))
    return found


def _followed(
    document: dict[str, JsonValue], written: JsonValue, pointer: str
) -> tuple[JsonValue, str]:
    """What ``written``, at ``pointer``, is after its local `$ref` is followed, and where."""
    node, seen = written, 0
    while isinstance(node, dict) and "$ref" in node and seen < 10:
        reference = node["$ref"]
        node = _component(document, reference)
        if not isinstance(reference, str):
            break
        pointer, seen = reference[1:], seen + 1
    return node, pointer


def _parameters_of(
    document: dict[str, JsonValue], lists: list[tuple[str, JsonValue]]
) -> tuple[tuple[dict[str, JsonValue], ...], tuple[str, ...]]:
    """The parameters of an operation, each with the pointer of its schema.

    ``lists`` are the `parameters` of the path item and of the operation, each with the
    pointer of its owner. A list that is not a list, an entry that is not an object and a
    reference that resolves to nothing give no parameter: the lint reports them.
    """
    parameters: list[dict[str, JsonValue]] = []
    schemas: list[str] = []
    for owner, listed in lists:
        for position, written in enumerate(listed if isinstance(listed, list) else []):
            target, pointer = _followed(document, written, f"{owner}/parameters/{position}")
            if isinstance(target, dict):
                parameters.append(target)
                schemas.append(pointer + "/schema")
    return tuple(parameters), tuple(schemas)


def operations_of(document: dict[str, JsonValue]) -> list[Operation]:
    """Return every operation of the contract, in the order of the document."""
    found: list[Operation] = []
    for template, item_pointer, item in path_items(document):
        for method in METHODS:
            operation = item.get(method)
            if not isinstance(operation, dict):
                continue
            parameters, schemas = _parameters_of(
                document,
                [
                    (item_pointer, item.get("parameters")),
                    (f"{item_pointer}/{method}", operation.get("parameters")),
                ],
            )
            identifier = operation.get("operationId")
            found.append(
                Operation(
                    identifier if isinstance(identifier, str) else "",
                    method,
                    template,
                    operation,
                    parameters,
                    item,
                    item_pointer,
                    schemas,
                )
            )
    return found


def _unlinted_findings(document: dict[str, JsonValue]) -> list[Finding]:
    """Parts of OpenAPI and JSON Schema the lint does not follow, which the contract may not use.

    Operations under `webhooks` or under the `callbacks` of an operation, a path item that has
    members beside its `$ref`, and `$id`, which would change the base that relative references
    of a schema resolve against.
    """
    findings: list[Finding] = []

    def refuse(path: list[str | int], what: str) -> None:
        message = f"{what}: the checker does not lint it, and the contract may not use it"
        findings.append(
            Finding(CONTRACT_PATH, Code.API_UNLINTED, message, pointer=pointer_of(path))
        )

    if _mapping(document.get("webhooks")):
        refuse(["webhooks"], "`webhooks` declares operations outside `paths`")
    for template, written in _mapping(document.get("paths")).items():
        if isinstance(written, dict) and "$ref" in written:
            extra = sorted(set(written) - _BESIDE_A_REFERENCE)
            if extra:
                refuse(["paths", template], f"a path item has {extra} beside its `$ref`")
            if not str(written["$ref"]).startswith("#/"):
                refuse(["paths", template, "$ref"], "a path item lies outside the contract")
    for path, node in _walk(document):
        if not isinstance(node, dict) or path[-1:] == ("properties",):
            continue
        if "callbacks" in node and len(path) >= 1 and path[-1] in METHODS:
            refuse([*path, "callbacks"], "`callbacks` declares operations outside `paths`")
        if "$id" in node:
            refuse([*path, "$id"], "`$id` changes the base that references resolve against")
    return findings


def _references(operation: Operation, item: JsonValue) -> set[str]:
    own = operation.document.get("parameters")
    shared = item.get("parameters") if isinstance(item, dict) else None
    listed = [
        *(own if isinstance(own, list) else []),
        *(shared if isinstance(shared, list) else []),
    ]
    return {str(p["$ref"]) for p in listed if isinstance(p, dict) and "$ref" in p}


def _rule_findings(document: dict[str, JsonValue], operations: list[Operation]) -> list[Finding]:
    """The rules of this repository on the operations of the contract."""
    findings: list[Finding] = []
    owners: dict[str, list[Operation]] = {}
    for operation in operations:
        where = operation.pointer
        label = f"{operation.method.upper()} {operation.template}"
        if not operation.operation_id:
            message = f"{label} has no `operationId`"
            findings.append(Finding(CONTRACT_PATH, Code.API_OPERATION_ID, message, pointer=where))
        else:
            owners.setdefault(operation.operation_id, []).append(operation)
        responses = operation.document.get("responses")
        codes = [str(code) for code in responses] if isinstance(responses, dict) else []
        if not any(code.startswith("2") for code in codes):
            message = f"{label} has no success response (2xx)"
            findings.append(Finding(CONTRACT_PATH, Code.API_NO_SUCCESS, message, pointer=where))
        errors = [code for code in codes if code[:1] in ("4", "5")]
        if not errors:
            message = f"{label} has no error response (4xx or 5xx)"
            findings.append(Finding(CONTRACT_PATH, Code.API_NO_ERROR, message, pointer=where))
        for code in errors:
            response = dereferenced(document, _mapping(responses).get(code))
            content = response.get("content") if isinstance(response, dict) else None
            media = content.get(JSON_MEDIA) if isinstance(content, dict) else None
            schema = media.get("schema") if isinstance(media, dict) else None
            if not (isinstance(schema, dict) and schema.get("$ref") == ERRORS_REF):
                message = f"{label}: the error response {code} does not carry `{ERRORS_REF}`"
                pointer = f"{operation.pointer}/responses/{code}"
                findings.append(
                    Finding(CONTRACT_PATH, Code.API_ERROR_BODY, message, pointer=pointer)
                )
        references = _references(operation, operation.item)
        if operation.method != "get" and IDEMPOTENCY_REF not in references:
            message = f"{label} changes state and does not take `{IDEMPOTENCY_REF}`"
            findings.append(Finding(CONTRACT_PATH, Code.API_CONVENTION, message, pointer=where))
        if _is_list(document, operation) and not {CURSOR_REF, LIMIT_REF} <= references:
            message = f"{label} returns a page and does not take `{CURSOR_REF}` and `{LIMIT_REF}`"
            findings.append(Finding(CONTRACT_PATH, Code.API_CONVENTION, message, pointer=where))
    for identifier, sharing in owners.items():
        if len(sharing) > 1:
            for operation in sharing:
                message = f"`operationId` {identifier!r} is not unique"
                findings.append(
                    Finding(
                        CONTRACT_PATH, Code.API_OPERATION_ID, message, pointer=operation.pointer
                    )
                )
    return findings


def _is_list(document: dict[str, JsonValue], operation: Operation) -> bool:
    responses = operation.document.get("responses")
    success = responses.get("200") if isinstance(responses, dict) else None
    success = dereferenced(document, success)
    content = success.get("content") if isinstance(success, dict) else None
    media = content.get(JSON_MEDIA) if isinstance(content, dict) else None
    schema = media.get("schema") if isinstance(media, dict) else None
    reference = schema.get("$ref") if isinstance(schema, dict) else None
    return isinstance(reference, str) and reference.endswith(PAGE_SUFFIX)


def _schema_roots(document: dict[str, JsonValue]) -> list[tuple[list[str | int], JsonValue]]:
    """Every schema of the contract that is not inside another: the component schemas, and the
    `schema` of every parameter, header and media type wherever it is written."""
    roots: list[tuple[list[str | int], JsonValue]] = [
        (["components", "schemas", name], schema)
        for name, schema in _mapping(_mapping(document.get("components")).get("schemas")).items()
    ]
    for path, node in _walk(document):
        if path[:2] == ("components", "schemas") or not path or path[-1] != "schema":
            continue
        if "schema" in path[:-1] or (len(path) >= 2 and path[-2] == "properties"):
            continue
        roots.append((list(path), node))
    return roots


def _schema_findings(document: dict[str, JsonValue]) -> list[Finding]:
    """Descriptions and closed objects in every schema of the contract, and the parameters."""
    findings: list[Finding] = []
    schemas = _mapping(_mapping(document.get("components")).get("schemas"))
    for name, schema in schemas.items():
        base: list[str | int] = ["components", "schemas", name]
        if not isinstance(schema, dict) or not schema.get("description"):
            message = f"the component schema {name!r} has no description"
            findings.append(
                Finding(CONTRACT_PATH, Code.API_UNDESCRIBED, message, pointer=pointer_of(base))
            )
    for base, schema in _schema_roots(document):
        for path, node in _walk(schema):
            if not isinstance(node, dict):
                continue
            where = pointer_of([*base, *path])
            if node.get("type") == "object" and "additionalProperties" not in node:
                message = "an object schema does not state `additionalProperties`"
                findings.append(
                    Finding(CONTRACT_PATH, Code.API_OPEN_OBJECT, message, pointer=where)
                )
            properties = _mapping(node.get("properties")) if path[-1:] != ("properties",) else {}
            for key, child in properties.items():
                if isinstance(child, dict) and not child.get("description") and "$ref" not in child:
                    message = f"the property {key!r} has no description"
                    pointer = pointer_of([*base, *path, "properties", key])
                    findings.append(
                        Finding(CONTRACT_PATH, Code.API_UNDESCRIBED, message, pointer=pointer)
                    )
    for path, node in _walk(document):
        if (
            len(path) >= 2
            and path[-2] == "parameters"
            and isinstance(node, dict)
            and "$ref" not in node
            and not node.get("description")
        ):
            message = f"the parameter {node.get('name')!r} has no description"
            findings.append(
                Finding(
                    CONTRACT_PATH, Code.API_UNDESCRIBED, message, pointer=pointer_of(list(path))
                )
            )
    return findings


def load_contract(root: Path, files: list[str]) -> tuple[Contract | None, list[Finding]]:
    """Read the contract; return it with the findings of reading it."""
    if CONTRACT_PATH not in files:
        return None, [Finding(CONTRACT_PATH, Code.API_MISSING, "the contract is missing")]
    try:
        document = load_document(root / CONTRACT_PATH)
    except DocumentError as error:
        return None, [error.finding(CONTRACT_PATH)]
    if not isinstance(document, dict):
        return None, [Finding(CONTRACT_PATH, Code.API_MISSING, "the contract is not an object")]
    registry = _registry_codes(root, files)
    api_codes = {
        code: entry
        for code, entry in registry.items()
        if code.startswith(API_AREA) and "status" in entry
    }
    severities = {
        code: severity
        for code, entry in registry.items()
        if isinstance(severity := entry.get("severity"), str)
    }
    return Contract(document, operations_of(document), codes=api_codes, severities=severities), []


def _registry_codes(root: Path, files: list[str]) -> dict[str, dict[str, JsonValue]]:
    """The entries of every code of the registry of diagnostic codes, by code."""
    if REGISTRY_PATH not in files:
        return {}
    try:
        registry = load_document(root / REGISTRY_PATH)
    except DocumentError:
        return {}
    codes = _mapping(registry).get("codes")
    return {code: entry for code, entry in _mapping(codes).items() if isinstance(entry, dict)}


def lint_contract(root: Path, contract: Contract) -> list[Finding]:
    """Every finding about the contract itself."""
    document = contract.document
    findings = _reference_findings(root, document)
    findings.extend(_unlinted_findings(document))
    # The library resolves references as it validates; one that leaves the specification,
    # or one that an `$id` would make resolve elsewhere, is reported above and never followed.
    if not findings:
        findings.extend(_structural_findings(root, document))
    findings.extend(_rule_findings(document, contract.operations))
    findings.extend(_schema_findings(document))
    if not contract.operations:
        findings.append(Finding(CONTRACT_PATH, Code.API_MISSING, "the contract has no operation"))
    return findings


def run_api(root: Path, files: list[str], schemas: SchemaSet) -> ApiReport:
    """Lint the contract and check every http case of the suite against it."""
    report = ApiReport()
    contract, findings = load_contract(root, files)
    report.findings.extend(findings)
    if contract is None:
        return report
    contract.schemas = schemas
    report.operations = len(contract.operations)
    report.codes = len(contract.codes)
    report.findings.extend(lint_contract(root, contract))
    if not contract.codes:
        message = "the registry gives no status for any code of the control API"
        report.findings.append(Finding(REGISTRY_PATH, Code.API_MISSING, message))
    from pgspec.http_cases import (  # noqa: PLC0415 - it imports this module
        check_http_cases,
        check_independent_sequences,
        fixed_run_ids,
    )

    findings, report.cases, report.requests = check_http_cases(root, files, contract)
    report.findings.extend(findings)
    report.fixed_runs = fixed_run_ids(root, files)
    findings, report.independent, report.independent_requests = check_independent_sequences(
        root, files, contract
    )
    report.findings.extend(findings)
    return report
