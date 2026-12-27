"""The events of the histories of decide and eval cases, checked against the event schema.

The case schema leaves an event of a decide case open, so that the format self-tests can give
fictional events; the events of the suite, and of the decide scenarios of the independent
expectations, are events of a run and must each validate against
`schemas/semantics/event.schema.json` (`PGC021`). So must every event of a history that an eval
case gives in `given.histories` — of the suite, of the eval self-tests and of the eval
scenarios of the independent expectations: a host derives an observation from it (H-EVAL-2).
"""

from collections.abc import Callable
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
EVAL_SELFTESTS = "conformance/selftest/eval/"


def holds_run_events(path: str) -> bool:
    """Whether ``path`` is a decide case whose history holds events of a run."""
    if not path.endswith(DATA_SUFFIXES):
        return False
    if path.startswith(f"{CASE_SUITE_ROOT}/decide/"):
        return True
    name = path.removeprefix(INDEPENDENT_SCENARIOS)
    return path.startswith(INDEPENDENT_SCENARIOS) and "/" not in name and name.startswith("decide-")


def holds_eval_histories(path: str) -> bool:
    """Whether ``path`` is an eval case, of the suite or a self-test, whose `given.histories`
    holds events of runs."""
    if not path.endswith(DATA_SUFFIXES):
        return False
    if path.startswith(f"{CASE_SUITE_ROOT}/eval/"):
        return "/" not in path.removeprefix(f"{CASE_SUITE_ROOT}/eval/")
    if path.startswith(INDEPENDENT_SCENARIOS):
        name = path.removeprefix(INDEPENDENT_SCENARIOS)
        return "/" not in name and name.startswith("eval-")
    name = path.removeprefix(EVAL_SELFTESTS)
    return path.startswith(EVAL_SELFTESTS) and "/" not in name and name.startswith("eval-")


def _histories(case: JsonValue, decide: bool) -> list[tuple[tuple[str | int, ...], JsonValue]]:
    """Every history of a case, with the place of its first event's parent: `given.history`
    of a decide case, or each history of `given.histories` of an eval case."""
    given = case.get("given") if isinstance(case, dict) else None
    if not isinstance(given, dict):
        return []
    if decide:
        return [(("given", "history"), given.get("history"))]
    histories = given.get("histories")
    if not isinstance(histories, dict):
        return []
    return [(("given", "histories", record), history) for record, history in histories.items()]


def check_histories(
    root: Path, files: list[str], schemas: SchemaSet
) -> tuple[list[Finding], int, int]:
    """Return the findings about the events of every decide and eval history, and the number
    of events checked of decide histories and of eval histories."""
    findings: list[Finding] = []
    counts = {True: 0, False: 0}
    if EVENT_SCHEMA_PATH not in schemas.schemas:
        cases = [path for path in files if holds_run_events(path) or holds_eval_histories(path)]
        return (
            [
                Finding(
                    path, Code.CASE_EVENT_INVALID, f"{EVENT_SCHEMA_PATH} is missing or not valid"
                )
                for path in cases
            ],
            0,
            0,
        )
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
        decide = holds_run_events(path)
        if not decide and not holds_eval_histories(path):
            continue
        try:
            case = load_yaml(read_text(root / path))
        except DocumentError:
            continue  # the check of the cases reports what cannot be read
        for place, history in _histories(case, decide):
            if isinstance(history, list):  # the case schema requires a list
                findings.extend(_check_events(path, place, history, validator))
                counts[decide] += len(history)
    if counts[True] == 0 and any(holds_run_events(path) for path in files):
        findings.append(
            Finding(".", Code.CASE_EVENT_INVALID, "no event of a decide history was checked")
        )
    if counts[False] == 0 and any(
        holds_eval_histories(path) and path.startswith(f"{CASE_SUITE_ROOT}/") for path in files
    ):
        findings.append(
            Finding(".", Code.CASE_EVENT_INVALID, "no event of an eval history was checked")
        )
    return findings, counts[True], counts[False]


def _check_events(
    path: str,
    place: tuple[str | int, ...],
    history: list[JsonValue],
    validator: Callable[[JsonValue], Validator],
) -> list[Finding]:
    """The findings about the events of one history, each at its place in the case."""
    findings: list[Finding] = []
    for index, event in enumerate(history):
        pointer = pointer_of((*place, index))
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
    return findings
