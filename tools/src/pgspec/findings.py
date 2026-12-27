"""Findings: what a check reports, with a stable code and a location."""

from dataclasses import dataclass
from enum import StrEnum


class Code(StrEnum):
    """Stable codes of the findings this tool reports."""

    # Tool environment.
    FILES_UNLISTABLE = "PGT001"
    DIAGNOSTICS_TABLE_INVALID = "PGT002"
    INTERNAL_ERROR = "PGT003"

    # Documents: reading and parsing.
    UNREADABLE = "PGD001"
    JSON_SYNTAX = "PGD002"
    YAML_SYNTAX = "PGD003"
    DUPLICATE_KEY = "PGD004"
    NOT_JSON_DATA = "PGD005"

    # Formatting: canonical form.
    JSON_NOT_CANONICAL = "PGF001"
    TRAILING_WHITESPACE = "PGF002"
    TAB_CHARACTER = "PGF003"
    FINAL_NEWLINE = "PGF004"
    INDENTATION = "PGF005"
    LINE_ENDING = "PGF006"

    # Schema files ("meta" level).
    SCHEMA_INVALID = "PGM001"
    SCHEMA_DIALECT = "PGM002"
    SCHEMA_ID = "PGM003"
    SCHEMA_TITLE = "PGM004"
    SCHEMA_DESCRIPTION = "PGM005"
    SCHEMA_REF_UNRESOLVED = "PGM006"
    SCHEMA_FORMAT_UNSUPPORTED = "PGM007"
    SCHEMA_OUTSIDE_PROFILE = "PGM008"
    PAIRS_OUTSIDE_PROFILE = "PGM009"
    PAIRS_CODE = "PGM010"
    PAIRS_MALFORMED = "PGM011"
    PAIRS_RULES = "PGM012"

    # Examples.
    EXAMPLE_UNINDEXED = "PGE001"
    INDEX_INVALID = "PGE002"
    VALID_EXAMPLE_REJECTED = "PGE003"
    INVALID_EXAMPLE_ACCEPTED = "PGE004"
    SIDECAR_MISSING = "PGE005"
    SIDECAR_INVALID = "PGE006"
    DIAGNOSTIC_MISSING = "PGE007"
    DIAGNOSTIC_UNEXPECTED = "PGE008"
    SIDECAR_ORPHAN = "PGE009"
    PACKAGE_FILE_INVALID = "PGE010"
    PACKAGE_REFERENCE_UNRESOLVED = "PGE011"
    PACKAGE_MALFORMED = "PGE012"
    LOCKED_REFERENCE_MISMATCH = "PGE013"
    LOCKED_DIGEST_MISMATCH = "PGE014"

    # Conformance cases.
    CASE_INVALID = "PGC001"
    CASE_DUPLICATE_ID = "PGC002"
    CASE_MISPLACED = "PGC003"
    CASE_SOURCE_UNKNOWN = "PGC004"
    CASE_WITHOUT_MANIFESTS = "PGC005"
    CASE_NOT_MET = "PGC006"
    CASE_PACKAGES_INVALID = "PGC007"
    CASE_PIN_MISMATCH = "PGC008"
    CASE_REFERENCE_MISMATCH = "PGC009"
    CASE_INEXACT_NUMBER = "PGC010"
    CASE_REQUEST_UNKNOWN = "PGC011"
    CASE_REQUEST_INVALID = "PGC012"
    CASE_RESPONSE_INVALID = "PGC013"
    CASE_OUTSIDE_STORE = "PGC014"
    CASE_GATE_RESULT_UNKNOWN = "PGC015"
    CASE_EVAL_INCONSISTENT = "PGC016"
    CASE_RULE_UNKNOWN = "PGC017"
    CASE_EXACT_SCORE = "PGC018"
    CASE_EVAL_WRONG = "PGC019"
    CASE_STANDARD_WRONG = "PGC020"
    CASE_EVENT_INVALID = "PGC021"

    # The control-API contract.
    API_MISSING = "PGO001"
    API_NOT_OPENAPI = "PGO002"
    API_REFERENCE_UNRESOLVED = "PGO003"
    API_OPERATION_ID = "PGO004"
    API_NO_SUCCESS = "PGO005"
    API_NO_ERROR = "PGO006"
    API_ERROR_BODY = "PGO007"
    API_CONVENTION = "PGO008"
    API_UNDESCRIBED = "PGO009"
    API_OPEN_OBJECT = "PGO010"
    API_UNLINTED = "PGO011"


@dataclass(frozen=True, order=True)
class Finding:
    """One problem at one place.

    ``path`` is relative to the repository root. At most one of ``line`` (1-based) and
    ``pointer`` (a JSON pointer into the parsed document) refines the location.
    """

    path: str
    code: Code
    message: str
    line: int | None = None
    pointer: str | None = None

    def render(self) -> str:
        """Return ``path[:line|#/json/pointer]: CODE message``."""
        location = self.path
        if self.line is not None:
            location += f":{self.line}"
        elif self.pointer is not None:
            location += f"#{self.pointer}"
        return f"{location}: {self.code.value} {self.message}"
