"""The events of the history of every decide case, checked against the schema of an event.

The case schema leaves an event of a decide case open, so that the format self-tests can give
fictional events; the events of the suite, and of the decide scenarios of the independent
expectations, are events of a run and must each validate against
`schemas/semantics/event.schema.json` (`PGC021`).
"""

from pathlib import Path

from jsonschema.protocols import Validator
from referencing.exceptions import Unresolvable

from pgspec.config import CASE_SUITE_ROOT, DATA_SUFFIXES, SPEC_BASE_URI
from pgspec.documents import DocumentError, JsonValue, load_yaml, pointer_of, read_text
from pgspec.findings import Code, Finding
from pgspec.schemas import ExactValidator, SchemaSet, validation_errors

EVENT_SCHEMA_PATH = "schemas/semantics/event.schema.json"
EVENT_SCHEMA_URI = SPEC_BASE_URI + EVENT_SCHEMA_PATH
INDEPENDENT_SCENARIOS = "conformance/selftest/eval/independent/"


def holds_run_events(path: str) -> bool:
    """Whether ``path`` is a decide case whose history holds events of a run."""
    if not path.endswith(DATA_SUFFIXES):
        return False
    if path.startswith(f"{CASE_SUITE_ROOT}/decide/"):
        return True
    name = path.removeprefix(INDEPENDENT_SCENARIOS)
    return path.startswith(INDEPENDENT_SCENARIOS) and "/" not in name and name.startswith("decide-")


def check_histories(root: Path, files: list[str], schemas: SchemaSet) -> tuple[list[Finding], int]:
    """Return the findings about the events of every decide case, and the number of events."""
    findings: list[Finding] = []
    events = 0
    if EVENT_SCHEMA_PATH not in schemas.schemas:
        cases = [path for path in files if holds_run_events(path)]
        return [
            Finding(path, Code.CASE_EVENT_INVALID, f"{EVENT_SCHEMA_PATH} is missing or not valid")
            for path in cases
        ], 0
    definitions = schemas.schemas[EVENT_SCHEMA_PATH].get("$defs")
    types: set[str] = set(definitions) if isinstance(definitions, dict) else set()

    def validator(event: JsonValue) -> Validator:
        # An event of a known type is validated against the definition of its type, so that
        # the finding names the member at fault rather than every branch of the schema.
        kind = event.get("type") if isinstance(event, dict) else None
        known = isinstance(kind, str) and kind in types
        target = f"{EVENT_SCHEMA_URI}#/$defs/{kind}" if known else EVENT_SCHEMA_URI
        return ExactValidator(
            {"$ref": target},
            registry=schemas.registry,
            format_checker=ExactValidator.FORMAT_CHECKER,
        )

    for path in files:
        if not holds_run_events(path):
            continue
        try:
            case = load_yaml(read_text(root / path))
        except DocumentError:
            continue  # the check of the cases reports what cannot be read
        given = case.get("given") if isinstance(case, dict) else None
        history: JsonValue = given.get("history") if isinstance(given, dict) else None
        if not isinstance(history, list):
            continue  # the case schema requires the history
        for index, event in enumerate(history):
            events += 1
            pointer = pointer_of(("given", "history", index))
            try:
                errors = validation_errors(validator(event), event)
            except Unresolvable as error:
                findings.append(
                    Finding(
                        path,
                        Code.CASE_EVENT_INVALID,
                        f"unresolvable reference: {error}",
                        pointer=pointer,
                    )
                )
                continue
            if errors:
                worst = min(errors, key=lambda e: (len(e.absolute_path), e.message))
                where = pointer_of(list(worst.absolute_path))
                findings.append(
                    Finding(
                        path,
                        Code.CASE_EVENT_INVALID,
                        f"the event is not an event of a run: {worst.message} (at {where!r})",
                        pointer=pointer,
                    )
                )
    if events == 0 and any(holds_run_events(path) for path in files):
        findings.append(
            Finding(".", Code.CASE_EVENT_INVALID, "no event of a decide history was checked")
        )
    return findings, events
