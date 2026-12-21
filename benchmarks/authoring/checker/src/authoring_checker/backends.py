"""The backends of the checker: what decides validity and the behaviour of expressions.

- `reference`: this checker, for every language. It is the default, and every committed run is
  replayed with it.
- `processgrid`: the Python engine `processgrid`, asked through the uv project
  `benchmarks/authoring/backend-processgrid/` (`authoring_checker.engine`). It serves CEL only:
  the engine knows no other expression language.

The structural assertions of a task are always this checker's: they are the benchmark's own.
"""

from __future__ import annotations

REFERENCE = "reference"
PROCESSGRID = "processgrid"
BACKENDS = (REFERENCE, PROCESSGRID)

SERVED: dict[str, tuple[str, ...]] = {
    REFERENCE: ("cel", "jsonata", "jmespath"),
    PROCESSGRID: ("cel",),
}
"""The languages each backend serves."""


def serves(backend: str, language: str) -> None:
    """Raise `ValueError` unless the backend is known and serves the language."""
    if backend not in SERVED:
        raise ValueError(f"unknown backend '{backend}'; one of {', '.join(BACKENDS)}")
    if language not in SERVED[backend]:
        served = ", ".join(SERVED[backend])
        raise ValueError(f"the backend '{backend}' serves {served}, not '{language}'")


def backend_for(backend: str, language: str) -> str:
    """The backend that checks a language when a run asks for `backend`.

    A run with the `processgrid` backend checks the languages it does not serve with the
    reference checker.
    """
    if backend not in SERVED:
        raise ValueError(f"unknown backend '{backend}'; one of {', '.join(BACKENDS)}")
    return backend if language in SERVED[backend] else REFERENCE
