"""The promoted copy of the expression prototypes is the spike's code."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

from authoring_checker import promote

from .conftest import SPEC_ROOT, TESTS

SPIKE = SPEC_ROOT / "spikes" / "expressions"


def test_copy_is_identical_to_the_spike() -> None:
    assert promote.differences(SPIKE) == [], "run: uv run python -m authoring_checker.promote"
    assert promote.main(["--check"]) == 0


def test_promote_writes_a_module_that_differs(tmp_path: Path) -> None:
    copy = tmp_path / "copy"
    assert promote.differences(SPIKE, copy) == list(promote.MODULES)
    assert promote.promoted("from expressions.cel import x\n") == (
        "from authoring_checker.expressions.cel import x\n"
    )


def test_library_pins_are_the_spikes() -> None:
    def pins(path: Path) -> dict[str, str]:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        out: dict[str, str] = {}
        for item in data["project"]["dependencies"]:
            name, _, version = re.split(r"(==)", str(item))
            out[name] = version
        return out

    mine = pins(TESTS.parent / "pyproject.toml")
    spike = pins(SPIKE / "pyproject.toml")
    for library in ("jmespath", "jsonata-python", "pyyaml"):
        assert mine[library] == spike[library]
