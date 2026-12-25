"""The canary of a channel: the bucket of a run and the version it is assigned to.

semantics/host/rollouts.md (H-ROLL-3, H-ROLL-4) fixes how a host divides the runs started
through a channel between its version and its canary: the first eight bytes of the SHA-256
hash of the identifier of the run, read as an unsigned big-endian integer, modulo 10 000,
compared with the percentage of the canary in basis points. The checker of the http cases
and the tests of the table of test vectors in that chapter compute it here.
"""

import hashlib
from decimal import Decimal
from fractions import Fraction

from pgspec.documents import JsonValue

BUCKETS = 10_000
_PREFIX_BYTES = 8


def run_integer(run_id: str) -> int:
    """The first eight bytes of the SHA-256 hash of the UTF-8 identifier, as an integer."""
    digest = hashlib.sha256(run_id.encode("utf-8")).digest()
    return int.from_bytes(digest[:_PREFIX_BYTES], "big", signed=False)


def bucket(run_id: str) -> int:
    """The bucket of a run, from 0 to 9999 (H-ROLL-3)."""
    return run_integer(run_id) % BUCKETS


def assigned_to_canary(run_id: str, percentage: int | Decimal | Fraction) -> bool:
    """Whether a run is assigned to a canary of ``percentage`` per cent (H-ROLL-4).

    The bucket is compared with the percentage times 100, exactly: a bucket equal to it is
    not less than it, and the run starts with the version of the channel.
    """
    return bucket(run_id) < Fraction(percentage) * 100


def _obj(value: JsonValue) -> dict[str, JsonValue]:
    return value if isinstance(value, dict) else {}


def channel_pointer(pointer: JsonValue) -> tuple[str | None, str | None, Fraction | None]:
    """The version of a channel pointer, and the version and percentage of its canary.

    A pointer is a version alone, or an object with `version` and an optional `canary`
    (docs/manifests/environment.md, Channels). What is missing or not of its type is
    ``None``.
    """
    if isinstance(pointer, str):
        return pointer, None, None
    rollout = _obj(pointer)
    version = rollout.get("version")
    canary = _obj(rollout.get("canary"))
    canary_version = canary.get("version")
    percentage = canary.get("percentage")
    exact = (
        Fraction(percentage)
        if isinstance(percentage, int | Decimal) and not isinstance(percentage, bool)
        else None
    )
    return (
        version if isinstance(version, str) else None,
        canary_version if isinstance(canary_version, str) else None,
        exact,
    )


def assigned_version(pointer: JsonValue, run_id: str) -> str | None:
    """The version a run of ``run_id`` started through a channel of ``pointer`` starts with."""
    version, canary, percentage = channel_pointer(pointer)
    if canary is not None and percentage is not None and assigned_to_canary(run_id, percentage):
        return canary
    return version


# ------------------------------------------------------------------ the test vectors

VECTORS_MARKER = "<!-- assignment-vectors -->"
MINIMUM_VECTORS = 10
_FIXED_COLUMNS = ("Run", "First eight bytes", "Integer", "Bucket")
_PERCENT_SUFFIX = " %"


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _code(cell: str) -> str:
    return cell[1:-1] if len(cell) >= 2 and cell[0] == cell[-1] == "`" else cell


def vector_problems(chapter: str) -> tuple[int, list[str]]:
    """Check the table of test vectors of assignment in the chapter of rollouts.

    The table follows the marker: a header with the run, the first eight bytes, the integer,
    the bucket and one column for each percentage, which includes 0 % and 100 %. Every row is
    computed again: its bytes, its integer, its bucket and the pointer it starts with at each
    percentage, `canary` or `version`. The table must have at least ten rows and a bucket
    exactly at the threshold of one of its percentages. Return the number of rows and the
    problems.
    """
    if VECTORS_MARKER not in chapter:
        return 0, ["the chapter has no table of test vectors after its marker"]
    lines = chapter.split(VECTORS_MARKER, 1)[1].strip("\n").splitlines()
    if len(lines) < 2 or not lines[0].startswith("|"):
        return 0, ["the table of test vectors has no header"]
    header = _cells(lines[0])
    problems: list[str] = []
    if tuple(header[: len(_FIXED_COLUMNS)]) != _FIXED_COLUMNS:
        problems.append(f"the header does not begin with the columns {list(_FIXED_COLUMNS)}")
        return 0, problems
    percentages: list[Fraction] = []
    for cell in header[len(_FIXED_COLUMNS) :]:
        try:
            percentages.append(Fraction(Decimal(cell.removesuffix(_PERCENT_SUFFIX))))
        except ArithmeticError:
            problems.append(f"the column {cell!r} is not a percentage")
    for boundary in (0, 100):
        if boundary not in percentages:
            problems.append(f"the table has no column for {boundary} %")
    rows = 0
    at_threshold = False
    for line in lines[2:]:
        if not line.startswith("|"):
            break
        rows += 1
        problems.extend(_row_problems(_cells(line), percentages))
        cells = _cells(line)
        if len(cells) > 3 and cells[3].isdigit():
            at_threshold |= any(int(cells[3]) == p * 100 for p in percentages if p)
    if rows < MINIMUM_VECTORS:
        problems.append(f"the table has {rows} test vectors, fewer than {MINIMUM_VECTORS}")
    if rows and not at_threshold:
        problems.append("no bucket of the table lies exactly at the threshold of a percentage")
    return rows, problems


def _row_problems(cells: list[str], percentages: list[Fraction]) -> list[str]:
    if len(cells) != len(_FIXED_COLUMNS) + len(percentages):
        return [f"the row {cells!r} does not have a cell for every column"]
    run_id = _code(cells[0])
    integer = run_integer(run_id)
    problems: list[str] = []
    expected = {
        "first eight bytes": (_code(cells[1]), f"{integer:016x}"),
        "integer": (cells[2], str(integer)),
        "bucket": (cells[3], str(integer % BUCKETS)),
    }
    for column, (written, computed) in expected.items():
        if written != computed:
            problems.append(f"{run_id}: the {column} is {written}, but the hash gives {computed}")
    for percentage, written in zip(percentages, cells[len(_FIXED_COLUMNS) :], strict=True):
        computed = "canary" if assigned_to_canary(run_id, percentage) else "version"
        if written != computed:
            problems.append(f"{run_id} at {percentage} %: the table says {written}, not {computed}")
    return problems
