"""Print the numbers of the spike: intents per language, static detection, prototype size."""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

from expressions.common.intents import LANGUAGES, load_all, run

ROOT = Path(__file__).resolve().parent.parent


def code_lines(path: Path) -> int:
    """Lines that are neither blank nor only a comment; docstrings count as code."""
    count = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            count += 1
    return count


def main() -> int:
    """Print the report; the exit status is 1 if an expression did not give its outcome."""
    intents = load_all()
    print(f"intents: {len(intents)}")
    failed = 0
    for language in LANGUAGES:
        results = [(intent, run(intent, language)) for intent in intents]
        statuses = Counter(result.status for _, result in results)
        failed += statuses["fail"]
        values = [i for i, _ in results if i.expect["outcome"] == "value"]
        errors = [i for i, _ in results if i.expect["outcome"] == "type-error"]
        inexpressible = [i.id for i, r in results if r.status == "inexpressible"]
        undetected = [i.id for i, r in results if r.status == "not-detected"]
        print(
            f"{language}: {len(values) - len(inexpressible)} of {len(values)} value intents "
            f"expressed; {len(errors) - len(undetected)} of {len(errors)} static errors "
            f"detected; {statuses['fail']} failed"
        )
        if inexpressible:
            print(f"  inexpressible: {', '.join(inexpressible)}")
        if undetected:
            print(f"  not detected before running: {', '.join(undetected)}")
    sizes = {
        path.name: code_lines(path)
        for path in sorted((ROOT / "cel").glob("*.py"))
        if path.name != "__init__.py"
    }
    print(
        "cel prototype, lines of code: "
        + ", ".join(f"{name} {lines}" for name, lines in sizes.items())
        + f"; total {sum(sizes.values())}"
    )
    shared = sum(code_lines(ROOT / "common" / name) for name in ("diagnostics.py", "embedding.py"))
    print(f"shared by every language (diagnostics, embedding): {shared}")
    for name in ("jsonata", "jmespath"):
        print(f"{name} adapter with names check: {code_lines(ROOT / name / 'adapter.py')}")
    print(f"names check shared by both adapters: {code_lines(ROOT / 'common' / 'names.py')}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
