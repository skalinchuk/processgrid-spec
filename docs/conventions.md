# Conventions

How the specification is written, versioned and changed. These conventions bind every contribution to this repository. With one exception they place no requirement on manifests or engines; those requirements are in [`schemas/`](../schemas/README.md), [`profiles/`](../profiles/README.md), [`semantics/`](../semantics/README.md) and [`conformance/`](../conformance/README.md). The exception is the section [Diagnostics](#diagnostics), which defines, together with the schema it describes, the format in which every diagnostic of the specification is expressed.

Each rule is marked with how it is enforced: either by the checker, `pgspec check`, with the code of the finding it reports (the codes are listed in [`tools/README.md`](../tools/README.md#finding-codes)), or **review-only**, which means that nothing but a reviewer stands behind it. [Enforcement at a glance](#enforcement-at-a-glance) collects the marks in one table.

## Normative language

The key words MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT, SHOULD, SHOULD NOT, RECOMMENDED, NOT RECOMMENDED, MAY and OPTIONAL are to be interpreted as described in BCP 14 ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) when, and only when, they appear in all capitals.

- A requirement MUST be written with one of these key words. A sentence without one requires nothing.
- The key words MUST NOT be written in capitals for emphasis.
- A requirement MUST be stated once, in one place. Other places link to it.
- A requirement SHOULD name who it binds: a manifest, an engine, a conformance case or a contributor.

Enforcement: review-only.

## Versioning

Two version numbers exist, and they are independent of each other.

**The version of the specification** identifies a release of this repository as a whole: schemas, profiles, semantics and conformance suite. It follows [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html). An engine claims conformance to a version of the specification.

- The specification is at version 0.x. While the major version is 0, a release that contains a [breaking change](#breaking-changes) MUST increase the minor version and reset the patch version to 0, and a release that contains none MUST increase the patch version and MUST NOT increase the minor version. The minor version therefore changes exactly when something breaks: additions, corrections and clarifications are all patch releases while the major version is 0. Two [worked examples](#worked-examples-during-0x) follow.
- From version 1.0.0 on, a release that contains a breaking change MUST increase the major version, a release that adds to the specification without breaking it MUST increase the minor version, and a release that only corrects or clarifies MUST increase the patch version.
- Every release has a section in [`CHANGELOG.md`](../CHANGELOG.md). Changes that are not yet released are collected under "Unreleased". An entry for a breaking change MUST be marked **Breaking**.

**The API version of manifests** is the value of `apiVersion` in a manifest, currently `processgrid/v1alpha1`. It identifies the generation of the manifest format that a manifest is written in, so that an engine can tell which schemas apply to it. Several releases of the specification can define the same API version. While an API version is an alpha version, a release of the specification MAY change it incompatibly; such a change is still a breaking change and is versioned and recorded as one. The rules for stable API versions will be written before the first one is published.

### Worked examples during 0.x

Both examples start from a released version 0.1.0 in which the schema of a kind has the required property `name` and nothing else.

**A breaking change: a new required property.** A release adds the property `owner` to the schema and lists it under `required`. A manifest that was valid under 0.1.0 and has no `owner` is now rejected, so [the change is breaking](#schemas). The release increases the minor version and is 0.2.0, not 0.1.1. Its entry in the changelog is marked **Breaking**.

**A non-breaking addition: a new optional property.** A release adds the property `labels` to the schema and does not require it. Every manifest that was valid under 0.1.0 stays valid, so the change is not breaking. The release increases the patch version and is 0.1.1, not 0.2.0: an addition does not increase the minor version on its own while the major version is 0. From version 1.0.0 on, the same addition would increase the minor version.

A release that contains both changes contains a breaking change, and is 0.2.0.

Enforcement: review-only.

## Breaking changes

A change is **breaking** when something that was correct under the previous release can be incorrect under the new one: a valid manifest, a conforming engine, or a program that consumes diagnostics. The lists below say what that means for each part of the specification. They are not exhaustive; the first sentence of this section decides.

### Schemas

Breaking:

- removing or renaming a manifest kind, a property or an enumerated value;
- narrowing what a schema accepts, so that a document that was valid becomes invalid: narrowing a type, adding or tightening a constraint such as `pattern`, `minimum` or `maxLength`, or closing an object that was open;
- adding a required property, or making an optional property required;
- changing the default of a property, or changing what a property means while its name and type stay the same;
- changing the `$id` of a schema, or moving or removing a definition that other schemas may refer to.

Not breaking:

- adding an optional property, a kind, or an enumerated value;
- widening a constraint, so that every document that was valid stays valid;
- changing a `title` or `description` without changing what is required.

Schemas are closed, so a manifest that uses an added property is rejected by an engine that implements an older release. That is expected: an engine conforms to the releases it claims and to no later one.

### Semantics

Breaking:

- any change after which, for some manifests and some event history that were valid under the previous release, an engine is required to emit different commands: other commands, other content, or another order where order is significant;
- a change after which an event history that was valid is rejected, or is interpreted as another state of the run;
- removing or renaming an event type or a command type, or a field of one, or changing what one means;
- a change after which an expression that was well-typed is rejected, has another type, or evaluates to another value for the same inputs.

Not breaking:

- adding an event type, a command type or a function that no existing manifest or history can involve;
- defining behaviour for a situation that the specification left undefined, as long as it had no required behaviour before.

### Diagnostic codes

The [rules for the stability of codes](#stability-of-codes-and-messages) apply. Breaking:

- removing a code, or reporting another code where a code was reported before, including splitting one code into more specific ones;
- changing the location that a code is reported at;
- changing the severity that a code is reported with between `error` and any other severity;
- changing the documented shape of `expected` or `actual` for a code.

Giving a code another meaning is not a breaking change that a release may make: it is forbidden outright.

Not breaking:

- adding a code for a rule that is new. Whether the new rule itself is breaking is decided by the two sections above;
- changing the wording of a `message` or of a `fix` description.

### Conformance suite

Changing the expected result of an existing conformance case is breaking, unless the case plainly contradicted the stated requirement and is corrected as a defect. Changing the case format so that an existing case or an existing runner is no longer correct is breaking. Adding a case for behaviour that is already specified is not.

Enforcement: review-only. The [RFC process](../rfcs/README.md#when-an-rfc-is-required) says which of these changes need an RFC.

### Defects found by an engine

An engine that runs the suite can find a case whose expected result it believes is wrong. Such a report is handled as follows.

- **What the engine reports.** The report gives the `id` of the case, the output the engine produced for it, and the requirement the engine reads, by its identifier or the link to its anchor, with the reading that leads to its output. A report without the requirement is a question, not a defect.
- **Who decides.** The maintainer decides whether the case, the requirement or the engine is wrong, as [GOVERNANCE.md](../GOVERNANCE.md) says. No engine's result settles the question: the requirement does.
- **What needs an RFC.** A case that plainly contradicts the requirement it states is corrected as a defect, without an RFC: the requirement stays as written and the case is brought into agreement with it. Any other change of the expected result of a case needs an RFC ([`rfcs/README.md`](../rfcs/README.md#when-an-rfc-is-required)), and is a [breaking change](#conformance-suite).
- **What version the correction gets.** The correction ships in the next release: a patch release when it is not breaking, and a release that increases the minor version when it is, as [Versioning](#versioning) says while the major version is 0. Every such release is published with the digest of its artefact ([Recording the digest of a release](consuming-the-spec.md#recording-the-digest-of-a-release)), and its changelog entry names the corrected case.
- **What an engine pins meanwhile.** Until the corrected release is published, an engine pins the release whose suite it passes, and moves to the corrected release once it is published. Engines do not patch cases locally: a case that an engine changed, skipped or replaced is a case it did not pass, and an engine that does not pass every active case of a release can claim no more than [partial conformance](../conformance/README.md#partial-conformance) to it ([Claiming conformance](../conformance/README.md#claiming-conformance)).
- **No case is weakened.** A correction never deletes a case and never makes it accept more than the requirement allows, for example by turning an exact comparison into a subset or by removing an expected diagnostic. When the requirement changes, the case changes with it and the new requirement gets cases of its own.

Enforcement: review-only.

## Writing schemas

### Dialect, identifier and location

- A schema MUST be valid under the JSON Schema 2020-12 meta-schema and MUST declare `$schema` as `https://json-schema.org/draft/2020-12/schema`. Enforced: `PGM001`, `PGM002`.
- A schema MUST declare `$id` as the base URI `https://processgrid.ai/spec/` followed by the path of the file in the repository, for example `https://processgrid.ai/spec/schemas/common/diagnostic.schema.json`. An identifier need not resolve; the domain is the project's own. Enforced: `PGM003`.
- A `$ref` MUST resolve to a schema of this repository or to a location inside the same file. A reference to another file SHOULD be written relative to the referring file, so that it does not repeat the base URI. Enforced: `PGM006` for resolution; the relative form is review-only.
- A schema file MUST be named `<name>.schema.json`, in lower case, with the words of the name separated by hyphens. The schema of a manifest kind is named after the kind and lies directly in `schemas/`: `process.schema.json` for `Process`, `eval-suite.schema.json` for `EvalSuite`. Review-only. The checker treats every file with the suffix `.schema.json` under `schemas/`, `profiles/`, `conformance/` and `benchmarks/` as a schema, and no other file.
- A file MUST define one manifest kind and no more. Review-only.
- A definition that more than one schema uses MUST lie in [`schemas/common/`](../schemas/common/README.md). A definition that one schema uses stays in the `$defs` of that schema. Review-only.

### Descriptions

- A schema MUST have a non-empty `title` and a non-empty `description` at its root. Enforced: `PGM004`, `PGM005`.
- Every property and every definition under `$defs` MUST have a `description`, either its own or that of the definition it refers to with `$ref`. Review-only: the checker looks at the root of the schema only.
- A description says what the value means and what it is for. It MUST NOT merely repeat the type or the name. It is written in complete sentences, in British spelling. Review-only.

### Closed objects

- An object schema MUST reject the properties it does not declare, with `additionalProperties: false`. Review-only; that every object schema states `additionalProperties` at all is enforced by `PGM008`.
- An object that is open by intent — a map from names chosen by the author to values, or a value whose schema is not yet published — is an exception. The schema MUST say in the `description` of that object that it is open and why. Review-only.

### Keywords

- A schema MUST NOT use `not`. A rule that needs negation is written positively or stated in the semantics. Enforced for the schemas the type profile binds: `PGM008`.
- A schema MUST NOT use `if`/`then`/`else`. A choice between shapes is written as a discriminated union. Enforced for the schemas the type profile binds: `PGM008`.
- A union (`oneOf` or `anyOf`) MUST be discriminated as the [type profile](../profiles/json-schema-profile.md#unions) requires: its branches have pairwise disjoint types, and the branches that admit objects all require one and the same property and fix it to a `const` value that no other branch has. This is what lets a validator name the one branch that was meant and report the mistakes inside it; see [Unions](diagnostics.md#unions) in the diagnostics of a schema violation. Enforced for the schemas the type profile binds: `PGM008`.
- A schema MUST use `format` only with the values the checker asserts: `date`, `email`, `idn-email`, `ipv4`, `ipv6`, `regex` and `uuid`. Enforced: `PGM007`.
- Every schema under `schemas/`, every schema of the conformance formats under `conformance/` and every schema of the benchmark formats under `benchmarks/` MUST be a profile schema of the [type profile](../profiles/json-schema-profile.md): valid under its meta-schema and satisfying every rule the meta-schema cannot express. Enforced: `PGM008`. The meta-schema of the profile itself, under `profiles/`, describes schemas and is not bound.

### Examples

- Every schema MUST be registered in [`schemas/index.json`](../schemas/index.json), which maps the name of an example directory to the path of the schema. The name is the file name without `.schema.json`, or a more specific name when that would be ambiguous. That an index entry names an existing, valid schema is enforced: `PGE002`. That every schema has an entry is review-only.
- Every registered schema MUST have at least one valid example in `examples/valid/<name>/` and at least one invalid example in `examples/invalid/<name>/`. Review-only: the checker checks every example that exists, but does not count them.
- A valid example MUST pass its schema. Enforced: `PGE003`.
- An invalid example MUST fail its schema, MUST be wrong in exactly one way, and MUST have a sidecar `<file>.expected.json` that lists every diagnostic it produces as a pair of `code` and `pointer`. Enforced: `PGE004` to `PGE009`, except "in exactly one way", which is review-only.
- An example MUST lie in a directory that the index names. Enforced: `PGE001`.

### Form of files

JSON and YAML files MUST be in the canonical form described in [`tools/README.md`](../tools/README.md#canonical-form): UTF-8, line feeds, two spaces of indentation, no duplicate keys. Enforced: `PGD001` to `PGD005` for reading and parsing, `PGF001` to `PGF006` for the form.

## Naming in manifests

A manifest has the envelope `apiVersion`, `kind`, `metadata` and `spec`.

- **`apiVersion`** is `processgrid/` followed by the API version: `v`, a positive integer and, for a version that is not yet stable, `alpha` or `beta` and a positive integer. It matches `^processgrid/v[1-9][0-9]*((alpha|beta)[1-9][0-9]*)?$`. The only API version at present is `processgrid/v1alpha1`. The first release of the specification is 0.1.0; its manifests are of the API version `processgrid/v1alpha1`.
- **`kind`** is written in PascalCase, without separators: `Process`, `EvalSuite`. It matches `^[A-Z][A-Za-z0-9]*$`.
- **`metadata.name`** is written in kebab-case: lower-case letters and digits in groups separated by single hyphens, beginning with a letter. It matches `^[a-z][a-z0-9]*(-[a-z0-9]+)*$` and is at most 63 characters long.
- **Property names** are written in camelCase and match `^[a-z][A-Za-z0-9]*$`. An abbreviation is treated as a word: `apiVersion`, `httpTimeout`, not `APIVersion` or `HTTPTimeout`. Keys of a map whose keys the author chooses, such as the names of variables, are data and not property names; the schema of the map states the rule for them.
- **Enumerated values** that the specification defines are written in lower case, in kebab-case when they have more than one word: `error`, `type-error`.

The same rules for property names and enumerated values apply to every other format this repository defines, such as diagnostics, conformance cases and results.

Enforcement: for manifests, the shared schemas in [`schemas/common/`](../schemas/common/README.md) enforce `apiVersion`, `kind` and `metadata.name` (explained in [the chapter on shared definitions](manifests/common.md)); for the examples of this repository that is `PGE003` and `PGE004`. The naming of properties and enumerated values in the schemas themselves stays review-only.

## Diagnostics

Every mistake the specification can name is reported as a **diagnostic**: a piece of data that says which rule was broken, where, what was expected, what was found and, when possible, how to fix it. A person or a program — an AI agent in particular — can then correct a manifest from the diagnostics alone, without executing anything.

The schema of a diagnostic is [`schemas/common/diagnostic.schema.json`](../schemas/common/diagnostic.schema.json). Examples are in [`examples/valid/diagnostic/`](../examples/valid/diagnostic) and [`examples/invalid/diagnostic/`](../examples/invalid/diagnostic).

```json
{
  "code": "PGS002",
  "severity": "error",
  "pointer": "/spec/limits/attempts",
  "source": "manifests/example.yaml",
  "message": "The value is a string, but an integer is required.",
  "expected": "integer",
  "actual": "string",
  "fix": {
    "description": "Write the number without quotation marks.",
    "replacement": {
      "pointer": "/spec/limits/attempts",
      "value": 3
    }
  }
}
```

### Fields

| Field | Required | Meaning |
| --- | --- | --- |
| `code` | yes | The stable identifier of the rule that was broken. See [Codes](#codes). |
| `severity` | yes | `error`, `warning` or `info`. See below. |
| `pointer` | yes | The location of the mistake: a JSON pointer ([RFC 6901](https://www.rfc-editor.org/rfc/rfc6901)) into the document named by `source`. |
| `source` | no | The name of the document that `pointer` points into. |
| `span` | no | The part of the string at `pointer` that the mistake is in. See below. |
| `message` | yes | One sentence for a human reader that says what is wrong. |
| `expected` | no | What the rule requires at the location, as JSON data. |
| `actual` | no | What was found at the location, as JSON data. |
| `fix` | no | A suggested correction. See [Suggested fixes](#suggested-fixes). |

A diagnostic has no other fields: the object is closed like every other.

**`severity`.** `error` means that the document is not valid; a set of documents is valid exactly when checking it produces no diagnostic of severity `error`. `warning` means that the document is valid but is probably not what its author meant. `info` is advice that needs no action. The severity a code is reported with is part of the definition of the code.

**`pointer`.** The pointer addresses a value in the data of the document, after parsing, not a position in its text: a YAML manifest is addressed as the JSON data it stands for. The empty string is the root. The pointer names the most specific value that the rule applies to. A mistake that consists of something missing is reported at the value that lacks it: a missing required property at the object that should have it. For violations of a schema, the location for every keyword is fixed in [Diagnostics of a schema violation](diagnostics.md#diagnostics-of-a-schema-violation).

**`source`.** A non-empty string that names one document among those that were checked: the path of a file, or the name a manifest was submitted under. It MAY be left out when exactly one document was checked. When more than one document was checked, every diagnostic MUST carry it.

**`span`.** When the value at `pointer` is a string and the mistake lies in a part of it — one token of an embedded expression, one component of a version range — `span` names that part as `{"start": s, "end": e}`: positions counted in Unicode code points from zero at the start of the string, `start` inclusive and `end` exclusive. `end` MUST NOT be less than `start`; `start` equal to `end` names the empty place between two code points, such as where something is missing. Both MUST be at most the length of the string. The positions count the code points of the string as JSON data, after the YAML or JSON text has been read, not the characters of the source text: a YAML escape or a folded line is counted as the code points it stands for. `span` MAY be given only when the value at `pointer` is a string, and is then a refinement of `pointer`, never a replacement for it. The schema checks that `start` and `end` are non-negative integers; the other rules are review-only for examples and binding on engines.

**`message`.** One sentence in English that can be read without the other fields. It does not replace them: whatever a program needs is in `code`, `pointer`, `expected`, `actual` and `fix`.

**`expected` and `actual`.** Any JSON values, in forms that can be compared with each other: the name of the required type and the name of the type found; the list of allowed values and the value found. The definition of a code MAY fix their shape; a program MAY rely on the shape only where it does. Of the codes of the area `S`, only `PGS019` fixes a shape, for a [discriminated union that no branch matches](diagnostics.md#the-diagnostic-of-an-unmatched-union).

### Suggested fixes

`fix` is a suggestion for correcting the mistake. It has a `description`, one sentence for a human reader that says what to change, and optionally a `replacement` that a program can apply:

| Field | Required | Meaning |
| --- | --- | --- |
| `fix.description` | yes | One sentence that says what to change. |
| `fix.replacement.pointer` | yes, in a replacement | A JSON pointer into the document named by the `source` of the diagnostic. |
| `fix.replacement.value` | yes, in a replacement | The JSON value to put there. `null` is a value like any other. |

A replacement is applied in one step: if `pointer` addresses an existing value, that value is replaced by `value`; if it addresses a member that does not exist yet of an object that exists, the member is added. Nothing else is allowed: a pointer whose parent does not exist, or that addresses a position beyond the end of an array, makes the replacement inapplicable, and a program MUST then ignore it. To remove something, the replacement addresses the object or array that contains it and gives the whole corrected value.

This is the smallest form that can express every correction of a single place: one location and one value, with no list of operations and nothing to interpret. A replacement MUST be offered only when it is the correction a careful author would most probably make. It remains a suggestion: it does not have to make the document valid, and a program that applies it MUST check the document again.

### Codes

A code has the form `PG`, one upper-case letter for the **area**, and three digits: `^PG[A-Z][0-9]{3}$`. The area says which part of the specification or of its tooling defines the code.

Areas in use:

| Area | Codes | Defined in | Reported about |
| --- | --- | --- | --- |
| `S` | `PGS001`–`PGS021`, `PGS099` | [`schemas/common/schema-diagnostics.json`](../schemas/common/schema-diagnostics.json) | A document that violates its schema. One code for each kind of violation. |
| `V` | `PGV001`–`PGV122` | [`docs/validation.md`](validation.md#the-catalogue) | A set of manifests that breaks a static rule beyond the schemas: references, types of edges, scopes, graphs, connections, secrets, effects, versions. |
| `X` | `PGX001`–`PGX009`, `PGX101`–`PGX119`, `PGX201`–`PGX218`, `PGX301`–`PGX310` | [`profiles/expression-cel.md`](../profiles/expression-cel.md#codes) | An expression: syntax errors, type errors and errors of evaluation. |
| `A` | `PGA001`–`PGA012` | [`api/README.md`](../api/README.md#the-catalogue) | A request to the control API that a host cannot carry out. |
| `T` | `PGT001`–`PGT003` | [`tools/README.md`](../tools/README.md#finding-codes) | The environment of the checker. |
| `D` | `PGD001`–`PGD005` | [`tools/README.md`](../tools/README.md#finding-codes) | A file that cannot be read or parsed as JSON data. |
| `F` | `PGF001`–`PGF006` | [`tools/README.md`](../tools/README.md#finding-codes) | A file that is not in canonical form. |
| `M` | `PGM001`–`PGM008` | [`tools/README.md`](../tools/README.md#finding-codes) | A schema file that breaks a rule for schemas. |
| `E` | `PGE001`–`PGE012` | [`tools/README.md`](../tools/README.md#finding-codes) | An example, its sidecar or the index, and the packages of the examples. |
| `C` | `PGC001`–`PGC006`, `PGC010`–`PGC014` | [`tools/README.md`](../tools/README.md#finding-codes) | A conformance case that violates the case format or its rules. |
| `O` | `PGO001`–`PGO011` | [`tools/README.md`](../tools/README.md#finding-codes) | The control-API contract that breaks a rule of OpenAPI or of this repository. |
| `B` | `PGB001`–`PGB007` | [`benchmarks/authoring/checker/README.md`](../benchmarks/authoring/checker/README.md#codes) | A solution of a task of the authoring benchmark that fails a check of the benchmark itself: a missing file, an assertion, the behaviour of an expression; or a check that could not be decided. |

The codes of the areas `S`, `V`, `X` and `A` are part of the specification: they are the diagnostics of a document that violates its schema, of manifests that break a static rule, of expressions, and of requests to the [control API](../api/README.md) of a host. The codes of the areas `T`, `D`, `F`, `M`, `E`, `C` and `O` are findings of the checker about this repository. The checker prints them as lines of text, not in the diagnostic format, and an engine never reports them. The codes of the area `B` are reported only by the reference checker of the authoring benchmark, in the diagnostic format, about a model's solution of a task; they are informative like the benchmark, and an engine never reports them.

Reserved areas, in which no code is assigned yet:

| Area | Reserved for |
| --- | --- |
| `R` | Run time: errors that an engine reports while a run executes. |
| `Z` | Synthetic codes for examples and for the self-tests of formats. A code of this area means nothing, is never defined and is never reported by an engine. |

Every code of every area is listed, with its title, its severity and the chapter that defines it, in the registry [`schemas/common/diagnostic-codes.json`](../schemas/common/diagnostic-codes.json); [Diagnostics](diagnostics.md) explains how the parts fit together.

Every other letter is unassigned. A new area is introduced by the change that assigns its first code.

### Stability of codes and messages

- A code is stable. Once a release of the specification contains a code, the code keeps its meaning in every later release.
- A code MUST NOT be reused: the code of a rule that was removed is never assigned to another rule.
- A code MUST NOT be given another meaning. A rule that changes so much that programs relying on the code would be misled gets a new code.
- Removing a code is a [breaking change](#diagnostic-codes).
- Codes are assigned in ascending order within their area. A gap that a removed code leaves is not filled.
- The wording of `message` and of `fix.description` is not stable. It MAY change in any release and MAY differ from one engine to another. A program MUST NOT parse it or compare it. Conformance cases compare diagnostics by `code`, `pointer` and `source`, never by `message`.
- What the specification fixes for a diagnostic is its `code`, its `severity` and its `pointer`. These are the same on every engine.

Enforcement: the pattern of a code, the values of `severity`, the syntax of `pointer` and the closed shape of a diagnostic are enforced for the examples of the diagnostic schema (`PGE003`, `PGE004`) and, for the codes in sidecars and in the table of the area `S`, by the checker (`PGE006`, `PGT002`). The stability rules and the rules about the content of the fields are review-only.

## How a change travels

A change in behaviour moves through the repository in this order, and is complete only when every step that applies to it is done:

1. **RFC, when one is required.** [`rfcs/README.md`](../rfcs/README.md#when-an-rfc-is-required) says when. The RFC is accepted before the specification changes.
2. **Schema or semantics.** The rule is written where it is normative: a schema in `schemas/`, a profile in `profiles/` or the text in `semantics/`. A new diagnostic gets its code here.
3. **Conformance cases.** Cases that exercise the rule are added to `conformance/`, including cases for the mistakes the rule is meant to catch, with the diagnostics expected for them.
4. **Examples.** Valid and invalid examples for every schema that changed are added or updated in `examples/`, with a sidecar for each invalid one.
5. **Changelog.** An entry is added under "Unreleased" in `CHANGELOG.md`, marked **Breaking** when the change is a breaking change.

Steps 2 to 5 MUST arrive in the same pull request, so that the parts of the specification never disagree with each other. Before review, `scripts/verify.sh` MUST pass.

Enforcement: `scripts/verify.sh` checks that what is in the repository is consistent — every example against its schema, every case against the case format. That a change brought its cases, its examples and its changelog entry is review-only.

## Enforcement at a glance

| Rule | Enforcement |
| --- | --- |
| Use of the BCP 14 key words | Review-only |
| Versioning, marking of breaking changes | Review-only |
| Schema is valid JSON Schema 2020-12 | `PGM001` |
| `$schema` names the 2020-12 dialect | `PGM002` |
| `$id` is the base URI plus the file path | `PGM003` |
| `$ref` resolves inside the repository | `PGM006` |
| `$ref` to another file is relative | Review-only |
| File name `<name>.schema.json`, lower case | Review-only |
| One kind per file | Review-only |
| Shared definitions in `schemas/common/` | Review-only |
| `title` and `description` at the root of a schema | `PGM004`, `PGM005` |
| `description` on every property and definition | Review-only |
| Quality of descriptions | Review-only |
| Closed objects; justified exceptions | Review-only |
| No `not`; no `if`/`then`/`else` | `PGM008` |
| Unions are discriminated | `PGM008` |
| Only asserted `format` values | `PGM007` |
| Schemas stay within the type profile | `PGM008` |
| Index entries name valid schemas | `PGE002` |
| Every schema is in the index | Review-only |
| At least one valid and one invalid example per schema | Review-only |
| Examples lie in an indexed directory | `PGE001` |
| Valid examples pass | `PGE003` |
| Invalid examples fail as their sidecar records | `PGE004`–`PGE009` |
| Invalid examples are wrong in exactly one way | Review-only |
| Files parse and are in canonical form | `PGD001`–`PGD005`, `PGF001`–`PGF006` |
| Naming in manifests | Review-only |
| Shape of a diagnostic | `PGE003`, `PGE004`, for the examples of the diagnostic schema only |
| Codes in sidecars and in the table of the area `S` are well-formed | `PGE006`, `PGT002` |
| Stability of codes | Review-only |
| Conformance cases follow the case format, have unique identifiers, lie at their path, name their sources and give at least one manifest | `PGC001`–`PGC005` |
| Schema-level validation cases are met by schema validation | `PGC006` |
| A validation case expects `PGV058` for every number of a manifest that canonical JSON changes | `PGC010` |
| A change brings its cases, examples and changelog entry | Review-only |
| Handling of a defect that an engine finds in a case | Review-only |
