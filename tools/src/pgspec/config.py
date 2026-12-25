"""Repository conventions the checker relies on, kept in one place."""

# Base of every schema identifier. Provisional: change it here and nowhere else.
SPEC_BASE_URI = "https://processgrid.ai/spec/"

JSON_SCHEMA_DIALECT = "https://json-schema.org/draft/2020-12/schema"

SCHEMA_ROOTS = ("schemas", "profiles", "conformance", "benchmarks")
SCHEMA_SUFFIX = ".schema.json"

# The meta-schema of the type profile, and the directories whose schemas the profile binds.
PROFILE_META_SCHEMA_PATH = "profiles/json-schema-profile.schema.json"
PROFILE_ROOTS = ("schemas", "conformance", "benchmarks")

INDEX_PATH = "schemas/index.json"
DIAGNOSTICS_PATH = "schemas/common/schema-diagnostics.json"

EXAMPLES_VALID = "examples/valid"
EXAMPLES_INVALID = "examples/invalid"
SIDECAR_SUFFIX = ".expected.json"

CASES_ROOT = "conformance"
CASE_SCHEMA_PATH = "conformance/case.schema.json"
CASE_RESULTS_DIR = "results"
# The suite proper: its cases lie at `<type>/<id>.yaml` below this directory.
CASE_SUITE_ROOT = "conformance/cases"

DATA_SUFFIXES = (".json", ".yaml", ".yml")
YAML_SUFFIXES = (".yaml", ".yml")

DIAGNOSTIC_CODE_PATTERN = r"^PG[A-Z][0-9]{3}$"

# Packages: directories with a descriptor, below these directories: the worked examples and
# the standard library, which is informative but shipped and checked like them.
PACKAGES_ROOT = "examples/packages"
LIBRARY_ROOT = "library"
PACKAGE_ROOTS = (PACKAGES_ROOT, LIBRARY_ROOT)
DESCRIPTOR_NAME = "processgrid.yaml"
LOCKFILE_NAME = "processgrid.lock"
# The kinds a manifest of a package has; the descriptor is the one `Package`.
MANIFEST_KINDS = (
    "Skill",
    "Agent",
    "Process",
    "Trigger",
    "Connection",
    "Environment",
    "Package",
    "EvalSuite",
    "Policy",
)

# The area of the diagnostics of a schema violation: the only ones the checker reports
# when it runs conformance cases.
SCHEMA_DIAGNOSTIC_AREA = "S"
# The version of the specification whose suite the checker runs, as its result file says.
SPEC_VERSION = "0.2.0"
CASE_RESULTS_PATH = "conformance/results/schema-level.json"
COVERAGE_PATH = "conformance/COVERAGE.md"
