"""The http cases of the suite against the control-API contract.

Every request of an http case under `conformance/cases/http/` must be an operation of the
contract, with parameters and a body that validate against it, or a body the case marks
as outside the contract that does not; every expected response must be one the operation
declares, with a body that validates against it. The operations the requests address are
also what the coverage report counts.
"""

import re
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

from pgspec.api import (
    API_AREA,
    ERRORS_REF,
    HTTP_CASES,
    INDEPENDENT_HTTP,
    INDEPENDENT_ROLLOUTS,
    JSON_MEDIA,
    Contract,
    Operation,
    dereferenced,
    request_segments,
    schema_errors,
    standalone_schema_problems,
)
from pgspec.config import DATA_SUFFIXES
from pgspec.digests import canonical, document_digest
from pgspec.documents import DocumentError, JsonValue, json_equal, load_document, pointer_of
from pgspec.findings import Code, Finding
from pgspec.rollouts import assigned_version, channel_pointer

# A placeholder for the members of a diagnostic that a case never compares.
_MESSAGE = "A diagnostic as the case expects it."


def is_http_case(path: str) -> bool:
    """Whether ``path`` is the place of an http case of the suite."""
    return path.startswith(HTTP_CASES) and path.endswith(DATA_SUFFIXES)


def _parameter_value(schema: JsonValue, text: str) -> JsonValue:
    """Read the text of a parameter as the type its schema has."""
    kind = schema.get("type") if isinstance(schema, dict) else None
    if kind == "integer" and re.fullmatch(r"-?[0-9]+", text):
        return int(text)
    if kind == "number" and re.fullmatch(r"-?[0-9]+(\.[0-9]+)?", text):
        return Decimal(text)
    if kind == "boolean" and text in ("true", "false"):
        return text == "true"
    return text


@dataclass(frozen=True)
class _Problem:
    """A way a request fails the contract: where in the request document, and what."""

    at: str
    message: str
    pointer: str


def _request_pointer(*parts: str | int) -> str:
    """The pointer of a part of the request document (api/README.md, The request document)."""
    return pointer_of(list(parts))


def _parameter_problems(
    contract: Contract, operation: Operation, request_path: str, where: str
) -> list[_Problem]:
    problems: list[_Problem] = []
    split = urlsplit(request_path)
    template = operation.segments()
    given = request_segments(request_path) or []
    values: dict[tuple[str, str], str] = {}
    for part, segment in zip(template, given, strict=False):
        if part.startswith("{") and part.endswith("}"):
            values[("path", part[1:-1])] = unquote(segment)
    for name, value in parse_qsl(split.query, keep_blank_values=True):
        if ("query", name) in values:
            message = f"the query parameter {name!r} is given twice"
            problems.append(_Problem(_request_pointer("query", name), message, where))
        values[("query", name)] = value
    declared = {
        (str(p.get("in")), str(p.get("name"))): p for p in operation.parameters if "name" in p
    }
    for (place, name), value in values.items():
        at = _request_pointer(place, name)
        parameter = declared.get((place, name))
        if parameter is None:
            message = f"{operation.operation_id} has no {place} parameter {name!r}"
            problems.append(_Problem(at, message, where))
            continue
        index = operation.parameters.index(parameter)
        schema = parameter.get("schema")
        pointer = _parameter_pointer(operation, index)
        for problem in contract.errors(pointer, _parameter_value(schema, value)):
            message = f"the {place} parameter {name!r} of {operation.operation_id}: {problem}"
            problems.append(_Problem(at, message, where))
    for (place, name), parameter in declared.items():
        # Every required parameter is compared with what the request supplies, not only the
        # ones it supplies: an omitted one is a violation at its place in the request document.
        required = place in ("path", "query") and parameter.get("required") is True
        if required and (place, name) not in values:
            message = f"{operation.operation_id} requires the {place} parameter {name!r}"
            problems.append(_Problem(_request_pointer(place, name), message, where))
    return problems


# Header fields that OpenAPI governs by the media types of an operation, not by parameters: a
# parameter of these names is ignored (OpenAPI 3.1.1, Parameter Object).
_CONTENT_HEADERS = ("accept", "content-type")


def _mapping_of(value: JsonValue) -> dict[str, JsonValue]:
    """Return ``value`` when it is an object, and the empty object otherwise."""
    return value if isinstance(value, dict) else {}


def _media_types(contract: Contract, node: JsonValue) -> set[str]:
    """The media types of the `content` of a request body or a response."""
    content = dereferenced(contract.document, node)
    media = content.get("content") if isinstance(content, dict) else None
    return set(media) if isinstance(media, dict) else set()


def _header_problems(
    contract: Contract,
    operation: Operation,
    request: dict[str, JsonValue],
    read: set[str],
    where: str,
) -> list[_Problem]:
    """The header fields of a request against the header parameters of its operation.

    ``read`` are the header fields the webhook trigger the request addresses reads: the header
    of its signature and those its `filter` and `input` read, or ``ANY_HEADER`` for all.
    """
    headers = request.get("headers")
    given = headers if isinstance(headers, dict) else {}
    declared = {
        str(p.get("name")).lower(): index
        for index, p in enumerate(operation.parameters)
        if p.get("in") == "header" and str(p.get("name")).lower() not in _CONTENT_HEADERS
    }
    problems: list[_Problem] = []
    for name, value in given.items():
        at = _request_pointer("headers", name)
        if name in declared:
            pointer = _parameter_pointer(operation, declared[name])
            for problem in contract.errors(pointer, value):
                message = f"the header {name!r} of {operation.operation_id}: {problem}"
                problems.append(_Problem(at, message, where + "/headers"))
        elif name in _CONTENT_HEADERS:
            responses = _mapping_of(operation.document.get("responses"))
            offered = (
                _media_types(contract, operation.document.get("requestBody"))
                if name == "content-type"
                else {
                    media
                    for response in responses.values()
                    for media in _media_types(contract, response)
                }
            )
            if str(value).split(";")[0].strip().lower() not in offered:
                message = (
                    f"the header {name!r} names {value!r}, which {operation.operation_id} "
                    f"does not declare: {sorted(offered)}"
                )
                problems.append(_Problem(at, message, where + "/headers"))
        elif name not in read and ANY_HEADER not in read:
            message = f"{operation.operation_id} has no header parameter {name!r}"
            problems.append(_Problem(at, message, where + "/headers"))
    for name, index in declared.items():
        if operation.parameters[index].get("required") is True and name not in given:
            message = f"{operation.operation_id} requires the header {name!r}"
            problems.append(_Problem("/headers", message, where))
    return problems


# The header fields an expression reads from the context of a webhook trigger: by a field
# selection, `trigger.headers.<name>`, or by an index with a string literal,
# `trigger.headers["<name>"]`. Any other reading of `trigger.headers` may read every field.
_HEADERS_READ = re.compile(r"trigger\s*\.\s*headers\b")
_HEADER_SELECTED = re.compile(
    r"""trigger\s*\.\s*headers\s*(?:\.\s*([A-Za-z_][A-Za-z0-9_]*)\b(?!\s*\()"""
    r"""|\[\s*(?:"([^"\\]*)"|'([^'\\]*)')\s*\])"""
)
# Stands for every header field, when an expression reads the map of header fields as a whole.
ANY_HEADER = "*"


def _strings(value: JsonValue) -> list[str]:
    """Every string inside ``value``, at any depth."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [text for item in value.values() for text in _strings(item)]
    if isinstance(value, list):
        return [text for item in value for text in _strings(item)]
    return []


def headers_read(spec: JsonValue) -> set[str]:
    """The header fields the `filter` and the `input` of a webhook trigger read, in lower case.

    The set holds ``ANY_HEADER`` when an expression reads `trigger.headers` other than by one
    named field (semantics/host/triggers.md, H-TRIG-38).
    """
    texts = _strings([spec.get("filter"), spec.get("input")]) if isinstance(spec, dict) else []
    found: set[str] = set()
    for text in texts:
        named = 0
        for match in _HEADER_SELECTED.finditer(text):
            named += 1
            found.add(next(group for group in match.groups() if group is not None).lower())
        if len(_HEADERS_READ.findall(text)) > named:
            found.add(ANY_HEADER)
    return found


def _trigger_headers(given: JsonValue) -> dict[str, set[str]]:
    """The header fields each trigger of a case reads, by the name of the trigger.

    They are the signature header of a webhook trigger, and the header fields its `filter` and
    its `input` read: the contract cannot declare them, because the manifest chooses them.
    """
    found: dict[str, set[str]] = {}
    manifests = given.get("manifests") if isinstance(given, dict) else None
    for manifest in _objects(list(manifests.values()) if isinstance(manifests, dict) else None):
        metadata, spec = manifest.get("metadata"), manifest.get("spec")
        name = metadata.get("name") if isinstance(metadata, dict) else None
        if manifest.get("kind") != "Trigger" or not isinstance(name, str):
            continue
        if not isinstance(spec, dict) or spec.get("type") != "webhook":
            continue
        signature = spec.get("signature")
        header = signature.get("header") if isinstance(signature, dict) else None
        names = found.setdefault(name, set())
        if isinstance(header, str):
            names.add(header.lower())
        names.update(headers_read(spec))
    return found


def _addressed_trigger(operation: Operation, request_path: str) -> str | None:
    """The trigger a request names in its path, when its operation takes one."""
    given = request_segments(request_path) or []
    for part, segment in zip(operation.segments(), given, strict=False):
        if part == "{trigger}":
            return unquote(segment)
    return None


def _parameter_pointer(operation: Operation, index: int) -> str:
    """The pointer of the schema of a parameter in the contract."""
    return operation.parameter_schemas[index]


def _request_body_pointer(contract: Contract, operation: Operation) -> tuple[str | None, bool]:
    """The pointer of the JSON schema of the request body, and whether a body is required."""
    body = dereferenced(contract.document, operation.document.get("requestBody"))
    if not isinstance(body, dict):
        return None, False
    content = body.get("content")
    if not isinstance(content, dict) or JSON_MEDIA not in content:
        return None, bool(body.get("required"))
    written = operation.document.get("requestBody")
    if isinstance(written, dict) and "$ref" in written:
        base = str(written["$ref"])[1:]
    else:
        base = f"{operation.pointer}/requestBody"
    pointer = f"{base}/content/{JSON_MEDIA.replace('/', '~1')}/schema"
    return pointer, bool(body.get("required"))


def _lies_within(at: str, part: str) -> bool:
    """Whether the place ``at`` of the request document is ``part`` or lies inside it."""
    return at == part or at.startswith(part + "/")


def _request_findings(
    contract: Contract,
    path: str,
    position: int,
    request: dict[str, JsonValue],
    triggers: dict[str, set[str]],
) -> tuple[Operation | None, list[Finding]]:
    """Check a request against its operation.

    A request marked `outsideContract` names the part of the request document it violates:
    it must fail the contract there, and pass it everywhere else.
    """
    where = f"/given/requests/{position}"
    method, target = str(request.get("method")), str(request.get("path"))
    operation = contract.match(method, target)
    if operation is None:
        message = f"{method} {target} is no operation of the contract"
        return None, [Finding(path, Code.CASE_REQUEST_UNKNOWN, message, pointer=where)]
    problems = _parameter_problems(contract, operation, target, where)
    trigger = _addressed_trigger(operation, target)
    named: set[str] = triggers.get(trigger, set()) if trigger is not None else set()
    problems.extend(_header_problems(contract, operation, request, named, where))
    pointer, required = _request_body_pointer(contract, operation)
    if "body" not in request:
        if required:
            message = f"{operation.operation_id} requires a body"
            problems.append(_Problem("/body", message, where))
    elif pointer is None:
        message = f"{operation.operation_id} takes no JSON body"
        problems.append(_Problem("/body", message, where + "/body"))
    else:
        problems.extend(
            _Problem(
                _request_pointer("body", *parts),
                f"the body does not validate against {operation.operation_id}: {problem}",
                where + "/body",
            )
            for parts, problem in contract.problems(pointer, request["body"])
        )
    outside = request.get("outsideContract")
    expected = [p for p in problems if isinstance(outside, str) and _lies_within(p.at, outside)]
    findings = [
        Finding(path, Code.CASE_REQUEST_INVALID, problem.message, pointer=problem.pointer)
        for problem in problems
        if problem not in expected
    ]
    if isinstance(outside, str) and not expected:
        message = (
            f"the request is marked `outsideContract` at {outside!r}, but it validates against "
            "the contract there"
        )
        findings.append(
            Finding(path, Code.CASE_REQUEST_INVALID, message, pointer=where + "/outsideContract")
        )
    return operation, findings


# The statuses a request marked `outsideContract` is rejected with, by the part it violates
# (conformance/README.md, http): the body with 422, a parameter of the path or the query with
# 400. A header field is rejected with a status of 4xx that the contract does not fix.
_REJECTION_STATUS = {"body": 422, "path": 400, "query": 400}
# The failures a host finds before it validates a request, each with the status it answers.
_EARLIER_FAILURES = {"authentication": 401, "signature": 401}


def _authenticated(contract: Contract, operation: Operation) -> bool:
    """Whether the operation lies behind the authentication hook of the host."""
    security = operation.document.get("security", contract.document.get("security"))
    return isinstance(security, list) and bool(security)


@dataclass(frozen=True)
class _Exchange:
    """One request of a case, the operation it addresses and the response the case expects."""

    path: str
    position: int
    operation: Operation
    request: dict[str, JsonValue]
    response: dict[str, JsonValue] | None


def _rejection_findings(contract: Contract, exchange: _Exchange) -> list[Finding]:
    """A request marked `outsideContract` expects its rejection, never a success.

    The status is the one the violated part is rejected with, unless the request names an
    earlier failure, which the host finds first: a request without `as` to an operation
    behind the authentication hook, or a webhook request whose signature does not verify.
    """
    path, position, operation = exchange.path, exchange.position, exchange.operation
    request, response = exchange.request, exchange.response
    where = f"/given/requests/{position}"
    outside, earlier = request.get("outsideContract"), request.get("earlierFailure")
    findings: list[Finding] = []

    def finding(code: Code, message: str, pointer: str) -> None:
        findings.append(Finding(path, code, message, pointer=pointer))

    if not isinstance(outside, str):
        if earlier is not None:
            message = "`earlierFailure` names a failure of a request not marked `outsideContract`"
            finding(Code.CASE_REQUEST_INVALID, message, where + "/earlierFailure")
        return findings
    unauthenticated = _authenticated(contract, operation) and "as" not in request
    expected: int | None = None
    if isinstance(earlier, str) and earlier in _EARLIER_FAILURES:
        expected = _EARLIER_FAILURES[earlier]
        if earlier == "authentication" and not unauthenticated:
            message = (
                "`earlierFailure` is `authentication`, but the request is authenticated or "
                f"{operation.operation_id} does not authenticate it"
            )
            finding(Code.CASE_REQUEST_INVALID, message, where + "/earlierFailure")
        if earlier == "signature" and _authenticated(contract, operation):
            message = f"`earlierFailure` is `signature`, but {operation.operation_id} has none"
            finding(Code.CASE_REQUEST_INVALID, message, where + "/earlierFailure")
    elif unauthenticated:
        message = (
            f"the request has no `as`, so {operation.operation_id} answers it with 401 before it "
            "reads the part outside the contract; name `earlierFailure: authentication`"
        )
        finding(Code.CASE_REQUEST_INVALID, message, where)
    else:
        expected = _REJECTION_STATUS.get(outside.split("/")[1])
    status = response.get("status") if response is not None else None
    if not isinstance(status, int):
        return findings
    at = f"/expect/responses/{position}/status"
    if expected is not None and status != expected:
        message = (
            f"the request is marked `outsideContract` at {outside!r}, so it is rejected with "
            f"{expected}, not answered with {status}"
        )
        finding(Code.CASE_RESPONSE_INVALID, message, at)
    elif expected is None and status // 100 != 4:
        message = (
            f"the request is marked `outsideContract` at {outside!r}, so it is rejected with a "
            f"status of 4xx, not answered with {status}"
        )
        finding(Code.CASE_RESPONSE_INVALID, message, at)
    return findings


def _declared_response(operation: Operation, status: int) -> str | None:
    responses = operation.document.get("responses")
    if not isinstance(responses, dict):
        return None
    for key in (str(status), f"{str(status)[0]}XX", "default"):
        if key in responses:
            return key
    return None


def _media_type(value: JsonValue) -> str | None:
    """The media type a `content-type` header field names, without its parameters."""
    return value.split(";")[0].strip().lower() if isinstance(value, str) else None


def _pointer_token(text: str) -> str:
    """``text`` as one token of a JSON pointer (RFC 6901)."""
    return text.replace("~", "~0").replace("/", "~1")


def _response_findings(contract: Contract, exchange: _Exchange) -> list[Finding]:
    """The expected response against the response its operation declares for its status.

    The declared response, for the media type the response is expected to have, is what a
    runner validates every actual response against before it applies the matchers of the
    case (conformance/README.md, http): an expectation that contradicts it can never pass.
    """
    path, operation, response = exchange.path, exchange.operation, exchange.response
    if response is None:
        return []
    where = f"/expect/responses/{exchange.position}"
    status = response.get("status")
    key = _declared_response(operation, status) if isinstance(status, int) else None
    if key is None or not isinstance(status, int):
        message = f"{operation.operation_id} declares no response {status}"
        return [Finding(path, Code.CASE_RESPONSE_INVALID, message, pointer=where + "/status")]
    responses = _mapping_of(operation.document.get("responses"))
    written = responses.get(key)
    declared = dereferenced(contract.document, written)
    content = _mapping_of(declared.get("content") if isinstance(declared, dict) else None)
    if isinstance(written, dict) and isinstance(reference := written.get("$ref"), str):
        base = reference[1:]
    else:
        base = f"{operation.pointer}/responses/{key}"
    label = f"{operation.operation_id} {key}"
    named = _media_type(_mapping_of(response.get("headers")).get("content-type"))
    body = response.get("body")
    problem = _media_problem(label, content, named, body)
    if problem is not None:
        message, at = problem
        return [Finding(path, Code.CASE_RESPONSE_INVALID, message, pointer=where + at)]
    stream = response.get("stream")
    if stream is not None:
        return _stream_findings(contract, _Stream(path, where, named), stream)
    if not isinstance(body, dict):
        # A response without a body matcher compares no body, but an error body holds an error.
        message = (
            f"the error response {label} expects no diagnostic of severity `error`, which "
            "every error body holds (api/README.md, Errors)"
        )
        missing = Finding(path, Code.CASE_RESPONSE_INVALID, message, pointer=where)
        return [missing] if status >= _ERROR_STATUS else []
    media = _mapping_of(content.get(JSON_MEDIA))
    schema_pointer = f"{base}/content/{_pointer_token(JSON_MEDIA)}/schema"
    place = _Expected(
        path, where, label, schema_pointer, status, media, _request_manifests(exchange.request)
    )
    return _body_findings(contract, place, body)


def _request_manifests(request: dict[str, JsonValue]) -> frozenset[str]:
    """The names of the manifests a request body gives, under `manifests`."""
    body = request.get("body")
    manifests = body.get("manifests") if isinstance(body, dict) else None
    return frozenset(manifests) if isinstance(manifests, dict) else frozenset()


def _media_problem(
    label: str, content: dict[str, JsonValue], named: str | None, body: JsonValue
) -> tuple[str, str] | None:
    """Why the media type of an expected response contradicts the declared one, and where.

    The media type the case names in `content-type` must be one the response declares, and
    a body matcher, which compares JSON data, needs a response whose body is JSON.
    """
    if named is not None and named not in content:
        return f"the response {label} declares no media type {named!r}: {sorted(content)}", (
            "/headers/content-type"
        )
    if not isinstance(body, dict):
        return None
    if not content:
        return f"the response {label} has no body to compare", "/body"
    if named is not None and named != JSON_MEDIA:
        return f"the body of the response is {named!r}, and a body matcher compares JSON", "/body"
    if JSON_MEDIA not in content:
        return f"the response {label} has no JSON body", "/body"
    return None


# The media type of a stream of server-sent events, and the final events of a run, the last
# event of every stream (semantics/interpreter.md, I-STATE-1).
EVENT_STREAM_MEDIA = "text/event-stream"
FINAL_EVENTS = ("run.completed", "run.failed", "run.cancelled")


@dataclass(frozen=True)
class _Stream:
    """Where an expected stream is: its case, its response, and the media type it names."""

    path: str
    where: str
    named: str | None


def _stream_findings(contract: Contract, place: _Stream, stream: JsonValue) -> list[Finding]:
    """A stream matcher: events of the history, in order, the last of them a final event.

    Each event has a type of the history, and its data matcher agrees with the schema of an
    event of that type the way a body matcher agrees with the declared response.
    """
    path, where = place.path, place.where + "/stream"
    findings: list[Finding] = []

    def finding(message: str, pointer: str) -> None:
        findings.append(Finding(path, Code.CASE_RESPONSE_INVALID, message, pointer=pointer))

    if place.named != EVENT_STREAM_MEDIA:
        message = f"a stream is compared only in a response the case names `{EVENT_STREAM_MEDIA}`"
        finding(message, place.where + "/headers")
    events = _mapping_of(stream).get("events")
    listed = _objects(events)
    if not listed or len(listed) != len(events if isinstance(events, list) else []):
        finding("the stream names no events, or an event that is not an object", where + "/events")
        return findings
    types = contract.event_types()
    for index, event in enumerate(listed):
        at = f"{where}/events/{index}"
        name = event.get("event")
        if not isinstance(name, str) or name not in types:
            finding(f"{name!r} is no type of an event of the history", at + "/event")
            continue
        findings.extend(_event_data_findings(contract, path, at, name, event.get("data")))
    last = listed[-1].get("event")
    if last not in FINAL_EVENTS:
        message = f"the stream ends after {last!r}, which is not a final event of the run"
        finding(message, f"{where}/events/{len(listed) - 1}/event")
    return findings


def _event_data_findings(
    contract: Contract, path: str, at: str, name: str, data: JsonValue
) -> list[Finding]:
    """The data matcher of one event of a stream, against the schema of its type."""
    findings: list[Finding] = []

    def finding(message: str, pointer: str) -> None:
        findings.append(Finding(path, Code.CASE_RESPONSE_INVALID, message, pointer=pointer))

    matcher = _mapping_of(data)
    match = matcher.get("match")
    if match == "equal":
        instance, member = matcher.get("value"), "value"
    elif match == "schema":
        schema = matcher.get("schema")
        for problem in standalone_schema_problems(schema):
            finding(f"the schema of the data is {problem}", at + "/data/schema")
        if "example" not in matcher:
            finding("the `schema` matcher has no `example`", at + "/data")
            return findings
        instance, member = matcher["example"], "example"
        for problem in schema_errors(schema, instance) if not findings else []:
            message = f"the example does not validate against the schema of the matcher: {problem}"
            finding(message, at + "/data/schema")
    else:
        finding("the data of an event is compared by `equal` or by `schema`", at + "/data")
        return findings
    for problem in contract.event_errors(name, instance):
        message = f"the {member} is not an event of the type {name!r}: {problem}"
        finding(message, f"{at}/data/{member}")
    return findings


@dataclass(frozen=True)
class _Expected:
    """Where an expected response is: its case, its place in the case, and in the contract."""

    path: str
    where: str
    label: str
    schema_pointer: str
    status: int
    # The media type object of the declared JSON body.
    media: dict[str, JsonValue]
    # The names of the manifests of the request body, which a `source` may name.
    manifests: frozenset[str] = frozenset()


def _body_findings(
    contract: Contract, place: _Expected, body: dict[str, JsonValue]
) -> list[Finding]:
    """Compare the expected body of a response with what the contract declares for it."""
    path, where, label = place.path, place.where, place.label
    schema_pointer = place.schema_pointer
    match = body.get("match")
    findings: list[Finding] = []

    def finding(message: str, pointer: str) -> None:
        findings.append(Finding(path, Code.CASE_RESPONSE_INVALID, message, pointer=pointer))

    if match == "equal":
        problems = contract.errors(schema_pointer, body.get("value"))
        for problem in problems:
            finding(f"the body does not validate against {label}: {problem}", where + "/body/value")
        value = body.get("value")
        if place.status >= _ERROR_STATUS and not problems and isinstance(value, dict):
            findings.extend(_error_findings(contract, place, value.get("diagnostics"), "value"))
    elif match == "diagnostics":
        schema = place.media.get("schema")
        if not isinstance(schema, dict) or schema.get("$ref") != ERRORS_REF:
            message = f"the response {label} is not an error body"
            return [Finding(path, Code.CASE_RESPONSE_INVALID, message, pointer=where + "/body")]
        listed = body.get("diagnostics")
        diagnostics: list[JsonValue] = [
            {
                **{k: v for k, v in item.items() if k in ("code", "pointer", "source")},
                "severity": item.get("severity", "error"),
                "message": _MESSAGE,
            }
            for item in _objects(listed)
        ]
        for problem in contract.errors(schema_pointer, {"diagnostics": diagnostics}):
            finding(f"the diagnostics do not form an error body: {problem}", where + "/body")
        findings.extend(_error_findings(contract, place, listed, None))
    elif match == "schema":
        findings.extend(_schema_matcher_findings(contract, place, body))
    return findings


def _schema_matcher_findings(
    contract: Contract, place: _Expected, body: dict[str, JsonValue]
) -> list[Finding]:
    """A `schema` matcher must agree with the declared response: its example passes both.

    A schema that no body the contract allows can pass, or that leaves out what the contract
    requires, is caught by the example, which is a body both accept.
    """
    path, where, label = place.path, place.where, place.label
    findings: list[Finding] = []

    def finding(message: str, pointer: str) -> None:
        findings.append(Finding(path, Code.CASE_RESPONSE_INVALID, message, pointer=pointer))

    schema = body.get("schema")
    invalid = standalone_schema_problems(schema)
    for problem in invalid:
        finding(f"the schema of the body is {problem}", where + "/body/schema")
    if "example" not in body:
        finding(
            "the `schema` matcher has no `example` that it and the contract accept", where + "/body"
        )
        return findings
    example = body["example"]
    for problem in [] if invalid else schema_errors(schema, example):
        finding(
            f"the example does not validate against the schema of the matcher: {problem}",
            where + "/body/schema",
        )
    declared = contract.errors(place.schema_pointer, example)
    for problem in declared:
        finding(
            f"the example does not validate against {label}: {problem}", where + "/body/example"
        )
    if place.status >= _ERROR_STATUS and not declared and isinstance(example, dict):
        listed = example.get("diagnostics")
        findings.extend(_error_findings(contract, place, listed, "example"))
        # The matcher must require an error itself: the declared error body requires a
        # diagnostic, not its severity, so the example with every error made a warning must
        # fail the matcher.
        weakened: dict[str, JsonValue] = dict(example)
        weakened["diagnostics"] = [
            {**item, "severity": "warning"} if item.get("severity") == "error" else item
            for item in _objects(listed)
        ]
        if not schema_errors(schema, weakened):
            message = "the `schema` matcher of an error response requires no error diagnostic"
            finding(message, where + "/body/schema")
    return findings


# A response with this status or a higher one is an error, whose body is `Errors`.
_ERROR_STATUS = 400


def _error_findings(
    contract: Contract, place: _Expected, listed: JsonValue, member: str | None
) -> list[Finding]:
    """The diagnostics an error response expects, against the catalogue of diagnostic codes.

    ``member`` is where in the body matcher the diagnostics are: under `value` of an `equal`
    matcher, under `example` of a `schema` matcher, or the `diagnostics` of a `diagnostics`
    matcher when it is ``None``. Whatever the matcher, every diagnostic has a code of the
    registry with the severity the registry gives it; a code of the control API has no
    `source`, and the status and the pointer its catalogue gives it; a `source` names a
    manifest of the request body; and at least one diagnostic has the severity `error`,
    which every error body holds (api/README.md, Errors).
    """
    inner = f"/{member}" if member else ""
    base = f"{place.where}/body{inner}/diagnostics"
    findings: list[Finding] = []

    def finding(message: str, pointer: str) -> None:
        findings.append(Finding(place.path, Code.CASE_RESPONSE_INVALID, message, pointer=pointer))

    errors = 0
    for index, item in enumerate(_objects(listed)):
        code = item.get("code")
        if not isinstance(code, str):
            continue
        where = f"{base}/{index}"
        registered = contract.severities.get(code)
        if registered is None:
            finding(f"{code} is no code of the registry of diagnostic codes", where + "/code")
        given = item.get("severity")
        if isinstance(given, str) and registered is not None and given != registered:
            finding(f"{code} has the severity {registered!r}, not {given!r}", where + "/severity")
        if (given if isinstance(given, str) else registered) == "error":
            errors += 1
        source = item.get("source")
        if code.startswith(API_AREA) and source is not None:
            message = f"{code} is about the request, not a manifest: it has no `source`"
            finding(message, where + "/source")
        elif isinstance(source, str) and source not in place.manifests:
            finding(f"`source` {source!r} names no manifest of the request body", where + "/source")
        status, pointer = contract.code_status(code)
        if status is not None and status != place.status:
            message = f"{code} is answered with {status}, not {place.status} (api/README.md)"
            finding(message, where + "/code")
        if pointer is not None and item.get("pointer") != pointer:
            message = (
                f"{code} is reported at {pointer!r}, not {item.get('pointer')!r} (api/README.md)"
            )
            finding(message, where + "/pointer")
    if errors == 0:
        message = f"the error response {place.label} expects no diagnostic of severity `error`"
        finding(message, base)
    return findings


def _objects(value: JsonValue) -> list[dict[str, JsonValue]]:
    """Return the objects of a list, or nothing when ``value`` is not a list."""
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _environments_with_a_store(given: dict[str, JsonValue]) -> set[str]:
    """The names of the `Environment` manifests of a case that have a ``secretStore``."""
    names: set[str] = set()
    manifests = given.get("manifests")
    for manifest in _objects(list(manifests.values()) if isinstance(manifests, dict) else None):
        metadata, spec = manifest.get("metadata"), manifest.get("spec")
        name = metadata.get("name") if isinstance(metadata, dict) else None
        if (
            manifest.get("kind") == "Environment"
            and isinstance(name, str)
            and isinstance(spec, dict)
            and isinstance(spec.get("secretStore"), dict)
        ):
            names.add(name)
    return names


def _secret_findings(path: str, given: JsonValue) -> list[Finding]:
    """Secrets given for an environment must lie in a secret store it has.

    A case that lists a secret, or gives the value of one, for an environment whose manifest
    has no `secretStore` describes a host that holds a secret the environment cannot supply
    (docs/manifests/environment.md, Secret store). A name outside the prefix of a store is
    not a finding: a store that several environments share holds the secrets of each.
    """
    if not isinstance(given, dict):
        return []
    stored = _environments_with_a_store(given)
    findings: list[Finding] = []
    for index, environment in enumerate(_objects(given.get("environments"))):
        name = environment.get("name")
        if (environment.get("secrets") or environment.get("secretValues")) and name not in stored:
            message = f"the environment '{name}' has no secret store, so it holds no secret"
            findings.append(
                Finding(
                    path, Code.CASE_OUTSIDE_STORE, message, pointer=f"/given/environments/{index}"
                )
            )
    return findings


def _version_digests(registry: dict[str, JsonValue]) -> set[str]:
    """The digests of the versions of the registry of a case, each of its manifest alone."""
    return {
        document_digest(version["manifest"], {})
        for version in _objects(registry.get("versions"))
        if "manifest" in version
    }


def _gate_result_findings(path: str, given: JsonValue) -> list[Finding]:
    """Every gate result must be stored against the digest of a version of the registry.

    A result counts for the version whose digest it is stored with and for no other
    (semantics/host/lifecycle.md, H-GATE-1): a result of a digest the registry of the case
    does not hold is never a result that counts, and tests nothing.
    """
    registry = given.get("registry") if isinstance(given, dict) else None
    if not isinstance(registry, dict):
        return []
    results = _objects(registry.get("gateResults"))
    digests: set[str] = _version_digests(registry) if results else set()
    findings: list[Finding] = []
    for index, result in enumerate(results):
        digest = result.get("digest")
        if isinstance(digest, str) and digest not in digests:
            message = f"{digest} is the digest of no version of the registry of the case"
            pointer = f"/given/registry/gateResults/{index}/digest"
            findings.append(Finding(path, Code.CASE_GATE_RESULT_UNKNOWN, message, pointer=pointer))
    return findings


# The operation whose request may fix the identifier of the run it starts, and the operations
# after which the state the case gives no longer says where a channel points.
_START_RUN = "startRun"
_MOVES = frozenset({"applyManifests", "applyPackage", "moveChannel", "rollBackChannel"})
_SUCCESS = 201
# The percentage of a canary that takes every run started through its channel.
_ALL = 100
# The index of the name of the process among the segments of the path of startRun.
_PROCESS_SEGMENT = 3
# The keywords of a schema that constrain nothing.
_ANNOTATIONS = frozenset({"title", "description", "$comment", "examples", "default"})


def _given_run_ids(given: dict[str, JsonValue]) -> set[str]:
    """The identifiers of the runs the host holds before the first request."""
    found: set[str] = set()
    for run in _objects(given.get("runs")):
        for event in _objects(run.get("history")):
            if event.get("type") == "run.started" and isinstance(event.get("runId"), str):
                found.add(str(event["runId"]))
    return found


def _channel_of_start(given: dict[str, JsonValue], target: str) -> JsonValue:
    """The pointer of the channel that a request to startRun names, from the given manifests."""
    segments = [unquote(part) for part in urlsplit(target).path.split("/")[1:]]
    environment, process, channel = segments[1], segments[3], segments[5]
    for manifest in _objects(list(_mapping_of(given.get("manifests")).values())):
        metadata = _mapping_of(manifest.get("metadata"))
        if manifest.get("kind") == "Environment" and metadata.get("name") == environment:
            channels = _mapping_of(_mapping_of(manifest.get("spec")).get("channels"))
            return _mapping_of(_mapping_of(channels.get("processes")).get(process)).get(channel)
    return None


def real_pins(given: dict[str, JsonValue], target: str) -> dict[str, dict[str, JsonValue]]:
    """The pin of every version of the registry of the process a request to startRun names.

    A pin is complete: the package, the name, the version and the digest of the manifest, as
    a run that started a version shows it in `process`. Keyed by the version.
    """
    segments = [unquote(part) for part in urlsplit(target).path.split("/")[1:]]
    name = segments[3] if len(segments) > _PROCESS_SEGMENT else None
    registry = _mapping_of(given.get("registry"))
    pins: dict[str, dict[str, JsonValue]] = {}
    for version in _objects(registry.get("versions")):
        manifest = _mapping_of(version.get("manifest"))
        metadata = _mapping_of(manifest.get("metadata"))
        number, package = metadata.get("version"), version.get("package")
        if (
            manifest.get("kind") == "Process"
            and metadata.get("name") == name
            and isinstance(number, str)
            and isinstance(package, str)
        ):
            digest = document_digest(version["manifest"], {})
            pins[number] = {"package": package, "name": name, "version": number, "digest": digest}
    return pins


def _pinned_by_equality(schema: JsonValue, member: str, value: JsonValue) -> bool:
    """Whether a schema requires ``member`` and admits for it ``value`` and nothing else.

    The schema states it at its root: ``member`` is in `required`, and its subschema under
    `properties` is `{"const": value}` or `{"enum": [value]}`, beside annotations alone.
    """
    root = _mapping_of(schema)
    required = root.get("required")
    sub = _mapping_of(_mapping_of(root.get("properties")).get(member))
    if not isinstance(required, list) or member not in required:
        return False
    constraints = {key for key in sub if key not in _ANNOTATIONS}
    if constraints == {"const"}:
        return json_equal(sub["const"], value)
    enum = sub.get("enum")
    return (
        constraints == {"enum"}
        and isinstance(enum, list)
        and len(enum) == 1
        and json_equal(enum[0], value)
    )


def _shown_version(response: dict[str, JsonValue]) -> tuple[str | None, JsonValue, JsonValue]:
    """The version of the run a response to startRun shows, its body and its schema.

    It is the `process.version` of the value of an `equal` matcher, or of the example of a
    `schema` matcher, whose schema is returned to be tried on another version.
    """
    body = _mapping_of(response.get("body"))
    shown = body.get("value") if body.get("match") == "equal" else body.get("example")
    version = _mapping_of(_mapping_of(shown).get("process")).get("version")
    schema = body.get("schema") if body.get("match") == "schema" else None
    return (version if isinstance(version, str) else None), shown, schema


@dataclass
class _FixedRun:
    """A request that fixes the identifier of its run, with what decides about it."""

    run_id: str
    position: int
    operation: str | None
    request: dict[str, JsonValue]
    response: dict[str, JsonValue] | None
    taken: bool
    moved: bool


def _run_id_findings(
    contract: Contract,
    path: str,
    given: JsonValue,
    requests: list[dict[str, JsonValue]],
    responses: list[dict[str, JsonValue]],
) -> list[Finding]:
    """A request that fixes the identifier of its run starts a run, and shows its version.

    `runId` is given only on a request to startRun, and names no run of `given.runs` and no
    run of another request. Such a request comes before any request that can move a channel,
    so that the given state says where the channel points; and a `201` that it expects shows,
    in its body, the version the run is assigned to by its identifier (H-ROLL-3, H-ROLL-4):
    the version of the channel, or its canary version. A `schema` matcher must reject the
    example with the other version of the channel.
    """
    state = given if isinstance(given, dict) else {}
    findings: list[Finding] = []
    seen = _given_run_ids(state)
    moved = False
    for position, request in enumerate(requests):
        operation = contract.match(str(request.get("method")), str(request.get("path")))
        operation_id = operation.operation_id if operation is not None else None
        run_id = request.get("runId")
        response = responses[position] if position < len(responses) else None
        if isinstance(run_id, str):
            fixed = _FixedRun(
                run_id, position, operation_id, request, response, run_id in seen, moved
            )
            findings.extend(_fixed_run_findings(path, state, fixed))
            seen.add(run_id)
        elif operation_id == _START_RUN and not moved and response is not None:
            findings.extend(_unfixed_run_findings(path, state, request, response, position))
        moved = moved or operation_id in _MOVES
    return findings


def _fixed_run_findings(path: str, given: dict[str, JsonValue], fixed: _FixedRun) -> list[Finding]:
    where = f"/given/requests/{fixed.position}/runId"
    problem: str | None = None
    if fixed.operation != _START_RUN:
        problem = f"`runId` is given on a request to {fixed.operation}, which starts no run"
    elif fixed.taken:
        problem = f"the run {fixed.run_id!r} is a run of `given.runs` or of an earlier request"
    elif fixed.moved and fixed.response is not None and fixed.response.get("status") == _SUCCESS:
        problem = (
            "the request follows a request that can move a channel, so the given state does "
            "not say which version the run is assigned to"
        )
    if problem is not None:
        return [Finding(path, Code.CASE_REQUEST_INVALID, problem, pointer=where)]
    if fixed.response is None or fixed.response.get("status") != _SUCCESS:
        return []
    at = f"/expect/responses/{fixed.position}/body"
    message, pointer = _assignment_problem(given, fixed, fixed.response)
    if message is None:
        return []
    return [Finding(path, Code.CASE_RESPONSE_INVALID, message, pointer=at + pointer)]


def _percent(percentage: Fraction) -> str:
    """A percentage of a canary as a decimal, as a manifest writes it."""
    return f"{Decimal(percentage.numerator) / Decimal(percentage.denominator):f}"


def _other_run_id(run_id: str) -> str:
    """An identifier of a run that is not ``run_id``."""
    return run_id + "-other" if not run_id.endswith("-other") else run_id + "-again"


def _with_member(shown: JsonValue, member: str, value: JsonValue) -> dict[str, JsonValue]:
    """The shown body with one member replaced: a run of another identifier or version."""
    swapped = dict(_mapping_of(shown))
    if member == "runId":
        swapped["runId"] = value
    else:
        swapped["process"] = {**_mapping_of(swapped.get("process")), "version": value}
    return swapped


def _unfixed_run_findings(
    path: str,
    given: dict[str, JsonValue],
    request: dict[str, JsonValue],
    response: dict[str, JsonValue],
    position: int,
) -> list[Finding]:
    """A `201` to a start without `runId` through a canary between 0 and 100 % fixes no version.

    The host chooses the identifier of the run, and the identifier alone decides whether the
    run starts with the version of the channel or with its canary version (H-ROLL-3,
    H-ROLL-4); a case can therefore expect either, but not one of them. An `equal` matcher
    that shows a version, or a `schema` matcher that rejects its example with the other
    version, expects one.
    """
    stable, canary, percentage = channel_pointer(_channel_of_start(given, str(request.get("path"))))
    version, shown, schema = _shown_version(response)
    if (
        response.get("status") != _SUCCESS
        or stable is None
        or canary is None
        or percentage is None
        or not 0 < percentage < _ALL
        or version is None
    ):
        return []
    other = stable if version == canary else canary
    pin = real_pins(given, str(request.get("path"))).get(other)
    at = f"/expect/responses/{position}/body"
    message = (
        f"the request gives no `runId` and the canary takes {_percent(percentage)} % of the "
        f"runs, so the host's choice of the identifier decides between {stable} and {canary}, "
        "but "
    )
    if schema is None:
        message += f"the body shows {version} alone"
        return [Finding(path, Code.CASE_RESPONSE_INVALID, message, pointer=at)]
    alternative: JsonValue = _with_member(shown, "process", other)
    if pin is not None:
        alternative = {**_mapping_of(shown), "process": dict(pin)}
    if schema_errors(schema, alternative):
        message += f"the schema of the body rejects the other version {other}"
        return [Finding(path, Code.CASE_RESPONSE_INVALID, message, pointer=at + "/schema")]
    return []


def _assignment_problem(
    given: dict[str, JsonValue], fixed: _FixedRun, response: dict[str, JsonValue]
) -> tuple[str | None, str]:
    """What is wrong with the run a `201` to a request that fixes its run shows.

    It shows the identifier the request fixes, and the complete pin of the version that
    identifier is assigned to; a `schema` matcher rejects its example with the other version
    of the channel and with every other real pin of the registry, and requires the identifier
    by equality, so that it accepts no other.
    """
    version, shown, schema = _shown_version(response)
    pointer = _channel_of_start(given, str(fixed.request.get("path")))
    assigned = assigned_version(pointer, fixed.run_id)
    if assigned is None:
        return "the given environment has no such channel, so no run can start through it", ""
    if version != assigned:
        return (
            f"the run {fixed.run_id!r} is assigned to {assigned} by its bucket, but the body "
            f"shows {version!r}",
            "",
        )
    found = _pin_problem(given, fixed, assigned, shown, schema)
    return found if found is not None else _run_id_problem(fixed, shown, schema)


def _pin_problem(
    given: dict[str, JsonValue],
    fixed: _FixedRun,
    assigned: str,
    shown: JsonValue,
    schema: JsonValue,
) -> tuple[str, str] | None:
    """The body pins the assigned version exactly: its complete pin, and no other."""
    stable, canary, _ = channel_pointer(_channel_of_start(given, str(fixed.request.get("path"))))
    other = stable if assigned == canary else canary
    if (
        schema is not None
        and other is not None
        and other != assigned
        and not schema_errors(schema, _with_member(shown, "process", other))
    ):
        return f"the schema of the body also accepts the other version {other}", "/schema"
    pins = real_pins(given, str(fixed.request.get("path")))
    pin = pins.get(assigned)
    process = _mapping_of(shown).get("process")
    if pin is not None and not json_equal(process, pin):
        return (
            f"the run {fixed.run_id!r} pins {canonical(pin)}, the version of the registry it is "
            f"assigned to, but the body shows {canonical(process)}",
            "",
        )
    for number, alternative in sorted(pins.items()):
        if (
            schema is not None
            and number != assigned
            and not schema_errors(schema, {**_mapping_of(shown), "process": alternative})
        ):
            return (
                f"the schema of the body also accepts the pin of {number} of the registry",
                "/schema",
            )
    return None


def _run_id_problem(
    fixed: _FixedRun, shown: JsonValue, schema: JsonValue
) -> tuple[str | None, str]:
    """The body shows the identifier the request fixes, and a schema admits no other."""
    shown_id = _mapping_of(shown).get("runId")
    if shown_id != fixed.run_id:
        return (
            f"the request fixes the run {fixed.run_id!r}, but the body shows the run {shown_id!r}",
            "",
        )
    if schema is None:
        return None, ""
    if not schema_errors(schema, _with_member(shown, "runId", _other_run_id(fixed.run_id))):
        return f"the schema of the body also accepts a run other than {fixed.run_id!r}", "/schema"
    if not _pinned_by_equality(schema, "runId", fixed.run_id):
        return (
            f"the schema of the body does not require `runId` to be {fixed.run_id!r} by `const` "
            "or by an `enum` of that one value, so it may accept another identifier",
            "/schema",
        )
    return None, ""


def check_http_case(
    contract: Contract, path: str, case: JsonValue
) -> tuple[list[Finding], int, list[str]]:
    """Check one http case; return the findings, the number of requests and the operations.

    A case without a request asks nothing of a host, whatever else it holds: a file that is
    not an object, or one whose `given.requests` is missing or empty, is a finding.
    """
    if not isinstance(case, dict):
        message = "the case is not an object, so it sends no request"
        return [Finding(path, Code.API_MISSING, message)], 0, []
    given, expect = case.get("given"), case.get("expect")
    requests = _objects(given.get("requests") if isinstance(given, dict) else None)
    responses = _objects(expect.get("responses") if isinstance(expect, dict) else None)
    findings: list[Finding] = _secret_findings(path, given) + _gate_result_findings(path, given)
    if not requests:
        message = "the case sends no request"
        findings.append(Finding(path, Code.API_MISSING, message, pointer="/given/requests"))
    if len(requests) != len(responses):
        message = f"{len(requests)} requests and {len(responses)} expected responses"
        findings.append(
            Finding(path, Code.CASE_RESPONSE_INVALID, message, pointer="/expect/responses")
        )
    cited: list[str] = []
    for position, request in enumerate(requests):
        operation, problems = _request_findings(
            contract, path, position, request, _trigger_headers(given)
        )
        findings.extend(problems)
        if operation is None:
            continue
        cited.append(operation.operation_id)
        response = responses[position] if position < len(responses) else None
        exchange = _Exchange(path, position, operation, request, response)
        findings.extend(_rejection_findings(contract, exchange))
        if position < len(responses):
            findings.extend(_response_findings(contract, exchange))
    findings.extend(_run_id_findings(contract, path, given, requests, responses))
    return findings, len(requests), cited


def operation_outcomes(contract: Contract, case: JsonValue) -> list[tuple[str, int | None]]:
    """The operation each request of an http case addresses, with the status it expects.

    A request marked `outsideContract` is rejected: its status is given only when it is one
    of 4xx, so that it never counts as a success, whatever its case expects.
    """
    given = case.get("given") if isinstance(case, dict) else None
    expect = case.get("expect") if isinstance(case, dict) else None
    responses = _objects(expect.get("responses") if isinstance(expect, dict) else None)
    outcomes: list[tuple[str, int | None]] = []
    for index, request in enumerate(
        _objects(given.get("requests") if isinstance(given, dict) else None)
    ):
        operation = contract.match(str(request.get("method")), str(request.get("path")))
        if operation is None:
            continue
        status = responses[index].get("status") if index < len(responses) else None
        known = status if isinstance(status, int) else None
        if "outsideContract" in request and known is not None and known // 100 != 4:
            known = None
        outcomes.append((operation.operation_id, known))
    return outcomes


def operations_cited(contract: Contract, case: JsonValue) -> list[str]:
    """The operations the requests of an http case address, each once, in order."""
    return list(dict.fromkeys(operation for operation, _ in operation_outcomes(contract, case)))


def _check_cases(
    root: Path, paths: list[str], contract: Contract
) -> tuple[list[Finding], int, int]:
    """Check the http cases at ``paths``; return the findings, the cases and the requests."""
    findings: list[Finding] = []
    cases = requests = 0
    for path in paths:
        cases += 1
        try:
            case = load_document(root / path)
        except DocumentError as error:
            findings.append(error.finding(path))
            continue
        problems, count, _cited = check_http_case(contract, path, case)
        findings.extend(problems)
        requests += count
    return findings, cases, requests


def check_http_cases(
    root: Path, files: list[str], contract: Contract
) -> tuple[list[Finding], int, int]:
    """Check every http case of the suite; return the findings, the cases and the requests."""
    findings, cases, requests = _check_cases(
        root, [path for path in files if is_http_case(path)], contract
    )
    if cases == 0:
        findings.append(Finding(HTTP_CASES, Code.API_MISSING, "the suite has no http case"))
    elif requests == 0:
        message = f"the {cases} http cases of the suite send no request"
        findings.append(Finding(HTTP_CASES, Code.API_MISSING, message))
    return findings, cases, requests


def fixed_run_ids(root: Path, files: list[str]) -> int:
    """The number of requests of the http cases of the suite that fix the identifier of a run."""
    count = 0
    for path in files:
        if not is_http_case(path):
            continue
        try:
            case = load_document(root / path)
        except DocumentError:
            continue
        given = case.get("given") if isinstance(case, dict) else None
        requests = _objects(given.get("requests") if isinstance(given, dict) else None)
        count += sum(1 for request in requests if "runId" in request)
    return count


def is_independent_sequence(path: str) -> bool:
    """Whether ``path`` is the place of an independent expectation for the http cases.

    Besides the directory of the independent http sequences, the independent scenarios of
    rollouts hold http sequences that show the assignment of runs to a canary; their names
    begin with `http-`, as their identifiers do.
    """
    if not path.endswith(DATA_SUFFIXES):
        return False
    if path.startswith(INDEPENDENT_HTTP):
        return True
    name = path.removeprefix(INDEPENDENT_ROLLOUTS)
    return path.startswith(INDEPENDENT_ROLLOUTS) and "/" not in name and name.startswith("http-")


def check_independent_sequences(
    root: Path, files: list[str], contract: Contract
) -> tuple[list[Finding], int, int]:
    """Check the independent expectations as http cases; none of them is a finding.

    They are self-tests, outside the suite, but each states what a host answers and so must
    hold to the contract as a case of the suite does. Return the findings, the sequences and
    their requests.
    """
    findings, sequences, requests = _check_cases(
        root, [path for path in files if is_independent_sequence(path)], contract
    )
    if sequences == 0:
        message = "there is no independent expectation for the http cases"
        findings.append(Finding(INDEPENDENT_HTTP, Code.API_MISSING, message))
    elif requests == 0:
        message = f"the {sequences} independent sequences send no request"
        findings.append(Finding(INDEPENDENT_HTTP, Code.API_MISSING, message))
    return findings, sequences, requests
