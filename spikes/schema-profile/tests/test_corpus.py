"""The emitter corpus covers every shape, once per library."""

from __future__ import annotations

import json

import pytest

from canonical import dumps
from shapes import EMITTERS, HERE, shape_ids


def test_at_least_forty_shapes() -> None:
    ids = shape_ids()
    assert len(ids) >= 40
    assert len(set(ids)) == len(ids)


@pytest.mark.parametrize("emitter", EMITTERS)
def test_every_shape_emitted_or_recorded(emitter: str) -> None:
    directory = HERE / "corpus" / emitter
    inexpressible = json.loads((directory / "inexpressible.json").read_text(encoding="utf-8"))
    emitted = {p.stem for p in directory.glob("*.json")} - {"inexpressible"}
    ids = set(shape_ids())
    assert emitted.isdisjoint(inexpressible)
    assert emitted | set(inexpressible) == ids
    assert all(isinstance(reason, str) and reason for reason in inexpressible.values())


@pytest.mark.parametrize("emitter", EMITTERS)
def test_corpus_is_canonical_json(emitter: str) -> None:
    for path in (HERE / "corpus" / emitter).glob("*.json"):
        text = path.read_text(encoding="utf-8")
        assert dumps(json.loads(text)) == text, path.name
