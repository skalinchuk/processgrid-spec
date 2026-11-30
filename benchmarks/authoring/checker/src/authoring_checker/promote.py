"""Copy the expression prototypes of `spikes/expressions/` into `authoring_checker.expressions`.

    python -m authoring_checker.promote [--check]

The copy differs from the spike only in its imports, `expressions.` becoming
`authoring_checker.expressions.`. With `--check` nothing is written and the exit status is 1
when a module differs.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Sequence
from pathlib import Path

from authoring_checker.spec import find_spec_root

MODULES = (
    "cel/api.py",
    "cel/celtypes.py",
    "cel/checker.py",
    "cel/evaluator.py",
    "cel/nodes.py",
    "cel/parser.py",
    "cel/regex_subset.py",
    "cel/values.py",
    "common/diagnostics.py",
    "common/embedding.py",
    "common/jsonequal.py",
    "common/names.py",
    "jmespath/adapter.py",
    "jsonata/adapter.py",
)
COPY = Path(__file__).resolve().parent / "expressions"


def promoted(text: str) -> str:
    """The text of a spike module as the copy holds it."""
    return re.sub(
        r"^(from|import) expressions\.", r"\1 authoring_checker.expressions.", text, flags=re.M
    )


def differences(spike: Path, copy: Path = COPY) -> list[str]:
    """The modules whose copy is not the promoted text of the spike's module."""
    out: list[str] = []
    for module in MODULES:
        source = spike / module
        target = copy / module
        expected = promoted(source.read_text(encoding="utf-8")) if source.is_file() else None
        current = target.read_text(encoding="utf-8") if target.is_file() else None
        if expected is None or expected != current:
            out.append(module)
    return out


def main(argv: Sequence[str] | None = None) -> int:
    """Copy the modules, or with `--check` report the ones that differ."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    spike = find_spec_root() / "spikes" / "expressions"
    changed = differences(spike)
    if "--check" in arguments:
        for module in changed:
            print(f"differs: {module}")  # noqa: T201
        return 1 if changed else 0
    for module in changed:
        target = COPY / module
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(promoted((spike / module).read_text(encoding="utf-8")), encoding="utf-8")
        print(f"copied: {module}")  # noqa: T201
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
