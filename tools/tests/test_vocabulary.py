"""The vocabulary of core effects: a table beside the schemas, checked like an example."""

import re

from pgspec.diagnostics import load_table
from pgspec.documents import load_document
from pgspec.repo import list_files
from pgspec.schemas import load_schemas

from .conftest import REPOSITORY_ROOT

EFFECTS = "schemas/common/effects.json"
DECLARATIONS = "schemas/common/effect-declarations.schema.json"
# A core effect has no namespace: `<domain>.<action>`.
CORE = re.compile(r"^[a-z][a-zA-Z0-9]*\.[a-z][a-zA-Z0-9]*$")


def test_core_effects_are_declarations_of_core_names() -> None:
    schemas, findings, _ = load_schemas(REPOSITORY_ROOT, list_files(REPOSITORY_ROOT))
    assert findings == []
    vocabulary = load_document(REPOSITORY_ROOT / EFFECTS)
    assert schemas.diagnose(DECLARATIONS, vocabulary, load_table(REPOSITORY_ROOT)) == []
    assert isinstance(vocabulary, dict)
    assert all(CORE.match(name) for name in vocabulary)


def test_core_effects_cover_what_the_specification_requires() -> None:
    vocabulary = load_document(REPOSITORY_ROOT / EFFECTS)
    assert isinstance(vocabulary, dict)
    required = {
        "network.read",
        "network.write",
        "filesystem.read",
        "filesystem.write",
        "message.send",
        "money.move",
        "database.write",
        "code.execute",
    }
    assert required <= set(vocabulary)
