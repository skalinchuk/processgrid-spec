# Changelog

All notable changes to the ProcessGrid specification are recorded in this file. The format follows [Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/), and the specification is versioned as described in [docs/conventions.md](docs/conventions.md#versioning). A breaking change is marked **Breaking** at the start of its entry.

## [Unreleased]

### Added

- The conventions of the specification: normative language, versioning and the definition of a breaking change, the rules for writing schemas, the naming rules for manifests, and how a change travels through the repository ([docs/conventions.md](docs/conventions.md)).
- The diagnostic format and its schema ([schemas/common/diagnostic.schema.json](schemas/common/diagnostic.schema.json)), with the areas of diagnostic codes and the rules for their stability.
- The format of conformance cases ([conformance/case.schema.json](conformance/case.schema.json)) with the case types `validation`, `expression` and `decide`, the comparison rules for each, and the reserved, not yet active types `eval` and `http` ([conformance/README.md](conformance/README.md)). A validation case whose expectation no engine could meet is rejected: validity together with a diagnostic of severity `error`, or invalidity without a diagnostic that can be the error.
- The format of the result file of a conformance run ([conformance/result.schema.json](conformance/result.schema.json)), and the conditions for claiming conformance and for reporting partial conformance. Conformance is 100 % of the active cases of the claimed version: a skipped case counts against it, and the formats have no notion of an optional feature.
- Self-tests of the case format in `conformance/selftest/`.
- The checker `pgspec`: numbers are compared exactly, a union is reduced by its discriminator so that a mistake inside the selected branch is reported at its own place, and references, regular expressions and conformance case identifiers are checked ([tools/README.md](tools/README.md)).
- A draft of the type profile, the subset of JSON Schema 2020-12 in which assignability between types is decidable, with its portable subset of regular expressions, and its meta-schema ([profiles/json-schema-profile.md](profiles/json-schema-profile.md), [profiles/json-schema-profile.schema.json](profiles/json-schema-profile.schema.json)). Draft: not yet binding on engines.
- A draft of the expression profile, a restricted subset of CEL with its grammar, typing rules against JSON Schemas, functions, limits and diagnostic codes; the pattern of `matches` uses the regular-expression subset of the type profile ([profiles/expression-cel.md](profiles/expression-cel.md)). Draft, under evaluation: not yet binding on engines.
- The `spikes/` directory for experiments that answer a design question before the specification commits to an answer, with two spikes: a JSON Schema profile with decidable assignability, measured against the schemas that Pydantic, Zod and TypeBox emit ([spikes/schema-profile/](spikes/schema-profile/README.md)), and the expression language of manifests, comparing CEL, JSONata and JMESPath ([spikes/expressions/](spikes/expressions/README.md)). The spikes are non-normative evidence for the profiles; `scripts/verify.sh` runs the checks of each.
