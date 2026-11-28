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


CONNECTION_TYPES = "schemas/common/connection-types.json"
CONNECTION_TYPE_DECLARATIONS = "schemas/common/connection-type-declarations.schema.json"
# A built-in connection type has no namespace: a name.
BUILT_IN_TYPE = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")


def test_built_in_connection_types_are_declarations_of_built_in_names() -> None:
    schemas, findings, _ = load_schemas(REPOSITORY_ROOT, list_files(REPOSITORY_ROOT))
    assert findings == []
    vocabulary = load_document(REPOSITORY_ROOT / CONNECTION_TYPES)
    table = load_table(REPOSITORY_ROOT)
    assert schemas.diagnose(CONNECTION_TYPE_DECLARATIONS, vocabulary, table) == []
    assert isinstance(vocabulary, dict)
    assert set(vocabulary) == {"model-provider"}
    assert all(BUILT_IN_TYPE.match(name) for name in vocabulary)


def test_the_model_provider_configuration_is_a_schema_file_beside_the_table() -> None:
    vocabulary = load_document(REPOSITORY_ROOT / CONNECTION_TYPES)
    assert isinstance(vocabulary, dict)
    declaration = vocabulary["model-provider"]
    assert isinstance(declaration, dict)
    secrets = declaration["secrets"]
    assert isinstance(secrets, dict)
    assert declaration["configuration"] == {"$ref": "model-provider-configuration.schema.json"}
    assert (REPOSITORY_ROOT / "schemas/common/model-provider-configuration.schema.json").is_file()
    assert set(secrets) == {"credentials"}
