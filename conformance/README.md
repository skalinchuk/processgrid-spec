# Conformance

The conformance suite: the test cases that every engine must pass, the format the cases are written in, and the format of the result an engine reports. This directory is normative and uses the BCP 14 key words as described in [the conventions](../docs/conventions.md#normative-language).

The case format and the result format are defined, and the suite holds its first cases. [`COVERAGE.md`](COVERAGE.md) says which codes and rules they cover.

## Contents

| Path | Contents |
| --- | --- |
| [`case.schema.json`](case.schema.json) | The schema of a conformance case. |
| [`result.schema.json`](result.schema.json) | The schema of the result file that the runner of an engine writes. |
| `cases/<type>/<id>.yaml` | The suite: the cases an engine runs. |
| [`COVERAGE.md`](COVERAGE.md) | The codes and rules the cases cover, and which validation cases the checker of this repository executes. Generated. |
| [`results/schema-level.json`](results/schema-level.json) | The result of the checker of this repository on the suite, in the result format. Generated. |
| [`selftest/`](selftest) | Cases that test the case format itself. They are [not part of the suite](#self-tests). |

Examples of cases and results that the schemas accept and reject are in [`examples/`](../examples/README.md), under `conformance-case` and `conformance-result`.

## A case is data only

A case states an input and the output that is expected for it, and nothing else. Nothing in the format requires executing code from this repository: there is no harness, no script and no fixture written in a programming language, and a case never names a file, a command or a network address that a runner would have to open. An engine brings its own **runner**, a program that reads the cases, hands each input to the engine, and compares what the engine produces with what the case expects, by the rules written here.

This works because the core of an engine is pure. Validating manifests, evaluating an expression and deciding on the next commands of a run are functions of their input; none of them needs a clock, a network or a model.

## What does not belong here

- Executable code of any kind.
- Anything specific to one engine or one programming language.
- Cases for behaviour that the specification does not define. If a case needs a rule that is not written in [`schemas/`](../schemas/README.md), [`profiles/`](../profiles/README.md) or [`semantics/`](../semantics/README.md), the rule is added there first.
- Measurements of quality or speed. Benchmarks belong in [`benchmarks/`](../benchmarks/README.md).

## Rules for cases

- A case tests one behaviour and says in its `description` which requirement it exercises.
- A case is deterministic: the same case gives the same result on every conforming engine.
- A case is never weakened or removed to make an engine pass. A case that is wrong is corrected through a change to the specification.
- A case is self-contained: everything a runner needs is in the one file.

## The case format

A case is one YAML file that holds one document. It is read by the YAML 1.2 core schema and holds only what JSON can hold. The file MUST validate against [`case.schema.json`](case.schema.json); the checker reports a file that does not as `PGC001`. The checker treats every `.yaml`, `.yml` and `.json` file under `conformance/` as a case, except `*.schema.json` files and files inside a `results/` directory, so no other data file can be kept in this directory.

A case of the suite lies at `cases/<type>/<id>.yaml`: the directory is named after its type and the file after its `id`.

### Envelope

Every case, of every type, has the same envelope:

| Field | Required | Meaning |
| --- | --- | --- |
| `formatVersion` | yes | The version of the case format, the integer `1`. |
| `id` | yes | The identifier of the case. |
| `type` | yes | The type of the case: `validation`, `expression`, `decide`, `http` or `eval`. |
| `title` | yes | A short name of the behaviour, at most 100 characters. |
| `description` | yes | What the case exercises and why the expected result is the right one. |
| `tags` | no | Labels in kebab-case for selecting and grouping cases. They never affect the result. |
| `rules` | no | The identifiers of the rules of the specification that the case exercises. They are free-form strings until the specification assigns identifiers to its rules. |
| `given` | yes | The input. Its shape depends on `type`. |
| `expect` | yes | The expected output. Its shape depends on `type`. |

The envelope is closed: a case has no other fields.

**`formatVersion`.** The number increases when the format changes the meaning of a case that the previous format admitted, so that an existing runner would read such a case wrongly. A change that only adds members or values to the format leaves it as it is; it is a [breaking change](../docs/conventions.md#conformance-suite) for runners, which have to implement the additions before they run the suite of a release that uses them. `formatVersion` versions the meaning of cases, not how a runner scores an engine's output against them: it stays `1` when only the scoring changes, as for the rule below that a reported diagnostic without `source` matches nothing in a case of more than one document, and for the new values of the members of expression cases; such a change is breaking for runners ([RFC 0005](../rfcs/0005-case-format-gaps.md#a-reported-diagnostic-without-source)). A runner MUST report a case whose `formatVersion` it does not know with the outcome `error` and MUST NOT guess at its meaning.

**`id`.** The identifier is written in kebab-case, matches `^[a-z][a-z0-9]*(-[a-z0-9]+)*$`, is at most 100 characters long and begins with the type of the case and a hyphen: `validation-`, `expression-`, `decide-`, `http-` or `eval-`. The rest says what is tested, most general part first, for example `decide-map-empty-collection`. The schema enforces the form and the prefix. An `id` MUST be unique among all cases of the repository, MUST NOT change once a release contains the case, and MUST NOT be reused after a case is removed: results refer to a case by its `id` alone. The checker reports two cases that share an `id` (`PGC002`) and a suite case that does not lie at `cases/<type>/<id>.yaml` (`PGC003`). Stability across releases is checked in review.

### Manifests are embedded

A case that needs manifests carries them itself, under `given.manifests`: a map from the **name** of each manifest to its content.

```yaml
given:
  manifests:
    processes/main.yaml:
      apiVersion: processgrid/v1alpha1
      kind: Process
      metadata:
        name: main
      spec: {}
```

- The name has the form of a relative file path with forward slashes, in lower case: it matches `^[a-z0-9][a-z0-9._-]*(/[a-z0-9][a-z0-9._-]*)*$`. It is a name, not a location: nothing is read from it. Diagnostics refer to a manifest by this name in `source`. A runner whose engine reads manifests from files MAY write each manifest to a file of that name in an empty directory.
- The content is the data that the YAML text of the manifest stands for. Any JSON value is accepted, because a validation case has to be able to give a manifest that is wrong in any way, including one that is not an object.
- The manifests of a case are the whole world of the case: a reference from one manifest to another resolves among them or not at all.
- The order of the manifests has no meaning.

A case cannot refer to a manifest in another file. Embedding was chosen over references to files, and not combined with them, for three reasons. A case that is one file can be read, reviewed, copied and sent to an engine as it is, with no rule for resolving paths and no way for a path to lead outside the repository. A case cannot change its meaning because someone edits a file that it shares with other cases. And the format stays free of anything a runner would have to fetch. The price is that cases repeat manifests; cases are small, and repetition in tests is cheaper than coupling.

### Comparing JSON values

Where this document says that two values are **equal**, it means equality of JSON data: `null` and booleans are equal when they are identical; strings are equal when they are the same sequence of Unicode code points, with no normalisation, so a composed and a decomposed form of one character are not equal; numbers are equal when they are mathematically equal, so `1` and `1.0` are equal; arrays are equal when they have the same length and equal items at each position; objects are equal when they have the same member names and equal values for each name, whatever the order of the members.

### `validation`

A validation case gives manifests and expects the diagnostics that validating them produces. The format of a diagnostic is defined in [the conventions](../docs/conventions.md#diagnostics).

```yaml
formatVersion: 1
id: validation-selftest-expects-diagnostics
type: validation
title: "Self-test: a validation case that expects diagnostics in two documents"
description: Exercises the case format only.
given:
  manifests:
    selftest/first.yaml:
      selftestItems:
        - fictional: 1
        - fictional: 2
    selftest/second.yaml:
      - a document does not have to be an object
expect:
  outcome: invalid
  diagnostics:
    - code: PGZ001
      pointer: /selftestItems/1/fictional
      source: selftest/first.yaml
      severity: error
    - code: PGZ002
      pointer: ""
      source: selftest/second.yaml
  additionalDiagnostics: allowed
```

| Field | Required | Meaning |
| --- | --- | --- |
| `given.manifests` | yes | The manifests, at least one. They are validated together, as one set. |
| `given.files` | no | The files of the packages, by name: the context **P** of [static validation](../docs/validation.md#what-is-checked-and-against-what). See [Context beyond the manifests](#context-beyond-the-manifests). |
| `given.environment` | no | The environment the manifests are checked for, the context **E**. |
| `given.registry` | no | The registry the manifests are applied to, the context **R**. |
| `given.now` | no | The time of the check. |
| `expect.outcome` | yes | `valid` or `invalid`. |
| `expect.diagnostics` | when the outcome is `invalid` | The diagnostics that must be reported, in any order. Which diagnostics the list can hold depends on the outcome; see [Expectations that cannot be met](#expectations-that-cannot-be-met). |
| `expect.additionalDiagnostics` | no | `forbidden` (the default) or `allowed`. |

An expected diagnostic has a `code` and a `pointer`, and optionally a `source`, a `severity` and an `expected`. The `source` is the name of one of the given manifests or of one of the files of [`given.files`](#context-beyond-the-manifests). It MAY be left out when the case gives exactly one document, counting its manifests and its files together, and MUST be present when the case gives more than one. The `expected` is the [`expected` member](#the-expected-member-of-a-diagnostic) the reported diagnostic must have.

The engine validates the given manifests statically, without executing anything. The case passes when all of the following hold:

1. **Outcome.** With `valid`, the engine reports no diagnostic of severity `error`. With `invalid`, it reports at least one.
2. **Expected diagnostics.** For every expected diagnostic, the engine reports a diagnostic with the same `code`, the same `pointer` and the same `source`. Where the expected diagnostic gives a `severity`, the reported one has that severity too. Where it gives an `expected`, the reported one has an `expected` member that is [equal](#comparing-json-values) to it.
3. **No others.** With `additionalDiagnostics: forbidden`, every reported diagnostic of severity `error` or `warning` is matched by an expected diagnostic in the sense of rule 2. With `allowed`, this rule does not apply.

In these rules the `code` and the `pointer` are compared as strings. A reported diagnostic without a `source` is taken to be about the only document of the case; when the case gives more than one, manifests and files together, such a diagnostic matches no expected diagnostic. In 0.1.0 it was taken to be about the only manifest even when the case also gave files; the change is breaking for runners ([RFC 0005](../rfcs/0005-case-format-gaps.md#a-reported-diagnostic-without-source)). A runner maps whatever its engine uses to identify a document to the name of the manifest or file. The reported diagnostics are compared as a set: a diagnostic that is reported twice counts once. The `message`, `actual` and `fix` of a diagnostic are never compared, and `expected` only where the case states it. A reported diagnostic of severity `info` is never a reason for a case to fail: rule 3 does not count it. An expected diagnostic of severity `info` is still compared by rule 2, and the case fails when it is not reported.

#### The `expected` member of a diagnostic

Where the definition of a code fixes the shape of the [`expected` member](../docs/conventions.md#fields) of its diagnostics, a validation case MAY state it in an expected diagnostic. It is then part of what the case requires: a reported diagnostic matches only if it has an `expected` member equal to the stated one as JSON data, and a diagnostic without `expected`, or with another, does not match. A runner MUST compare it; a runner that ignores a stated `expected` passes cases that its engine fails and is not conforming. A case MUST NOT state `expected` for a code whose definition does not fix its shape. The self-test [`validation-selftest-expects-expected-member`](selftest/validation/validation-selftest-expects-expected-member.yaml) shows the comparison.

#### Context beyond the manifests

Some static rules need more than the manifests: the files of a package, the environment the manifests are checked for, the registry they are applied to, or the time. The [catalogue](../docs/validation.md#the-catalogue) names, for each rule, the contexts it needs. A validation case gives a context by one optional member of `given` each, as data. **A context that a case leaves out is not given**, and an engine MUST NOT check the rules that need it for that case; a context that a case gives is the whole of that context. The context **N**, what an engine itself supports, cannot be given: rules that depend on it have no case, and [`COVERAGE.md`](COVERAGE.md) lists them as engine-specific.

**Packages in a case.** The names of the manifests and of the files are paths, and they say which package each belongs to. A manifest of the kind `Package` whose name is `processgrid.yaml`, or ends in `/processgrid.yaml`, is the descriptor of a package whose root is the directory of that name. The descriptor may be embedded or given as a file of [`files`](#context-beyond-the-manifests): a file of that name is a file of manifests wherever it lies, and when it reads as a manifest of the kind `Package` it is the descriptor exactly as an embedded one would be; when it cannot be read, it is reported by the rules of [Reading a manifest](../docs/manifests/common.md#reading-a-manifest) like any other file of manifests, and the case has no descriptor at that root, which is then the root of no package. Every other manifest and file belongs to the package at the nearest root above it, or to no package when no root lies above it, and is a file of that package at its name relative to the root; a descriptor below the root of another package is the root of a package of its own, as [The manifests of a package](../docs/manifests/package.md#the-manifests-of-a-package) says, so what lies below it belongs to it and not to the package around it, whether or not a path of `manifests` of the descriptor around it leads there; an embedded manifest is, for every rule about packages and files, a file of its package. The packages of a case are its descriptors: a dependency resolves among them by name and range, and they are the packages available to it. A case without a descriptor has no package: its manifests form one set in which every manifest sees every other, and there are no declarations of packages.

**`files`** gives the files of the packages other than the embedded manifests, as a map from the name of each file to its content: a string is a text file, written in UTF-8; `{type: bytes, base64: …}` is a file of the bytes the base64 text encodes; `{type: link, target: …}` is a symbolic link to the path written in `target`. With `files`, the case gives the context **P**: every file of every package is in the map or is an embedded manifest, and a file that is in neither does not exist. A file whose name ends in `.yaml` or `.yml` and that lies where manifests are looked for — the paths of `manifests` of its descriptor, or anywhere in its package or in a case without a descriptor — is a file of manifests and is read by the rules of [Reading a manifest](../docs/manifests/common.md#reading-a-manifest), so that a case can give a manifest that cannot be read as JSON data at all. A name in `files` is never also the name of an embedded manifest. An expected diagnostic names a file of `files` in its `source` by [the rules of `source`](#validation).

**`environment`** gives the context **E**: `name` is the `metadata.name` of an `Environment` manifest of the case, the one the manifests are checked for; `secrets` lists the full names of the secrets its secret store holds, the prefix included; `principals` lists the users and groups that exist in it, as `user:<id>` and `group:<id>`. A list that is left out is empty.

**`registry`** gives the context **R**: `versions` are the versions applied before, each with its `manifest`, as JSON data, and its `state`. The embedded manifests of a versioned kind are being applied to this registry, and the rules about applying versions are checked for them. `transition`, when given, requests a change of the state of one version, named by `kind`, `name` and `version`, to `to`, after the manifests are applied. The digest of a version is the digest of its manifest by [the digest rule](../docs/versioning.md#the-digest-rule).

**`now`** is the instant of the check, an RFC 3339 date and time with an offset. Only a rule that says it reads the time of the deployment reads it.

#### Expectations that cannot be met

A set of documents is valid exactly when no diagnostic of severity `error` is reported for it. An expectation that contradicts this could be met by no engine, so the case format rejects it:

- With the outcome `valid`, an expected diagnostic MUST NOT have the severity `error`. The list MAY name diagnostics of severity `warning` or `info` that must be reported. An expected diagnostic without a `severity` is allowed, and can only be matched by a warning or by advice, because an error would contradict the outcome.
- With the outcome `invalid`, the list MUST begin with a diagnostic that can be the error: one whose `severity` is `error`, or one without a `severity`. A list that is empty, or in which every diagnostic is explicitly a `warning` or `info`, names no reason for the invalidity. This holds for both values of `additionalDiagnostics`: with `forbidden` no engine could pass such a case, and with `allowed` the case would expect an error without naming one, which tests nothing. The place of that diagnostic is the only thing about the order of the list that the format fixes, and it does not affect the comparison: the diagnostics are still matched in any order. Fixing it lets the schema, which stays inside the [type profile](../profiles/json-schema-profile.md), check the rule without comparing the items of the list with each other.
- A case MUST NOT list two expected diagnostics with the same `code`, `pointer` and `source`. They would be matched by one reported diagnostic, and if their severities differ, by none.

The schema enforces the first two rules. It cannot express the third, which compares the items of a list with each other by some of their members, nor the two rules about `source` above, nor that `given.manifests` holds at least one manifest. The checker enforces the rules about `source` (`PGC004`) and the one about the manifests (`PGC005`); the rule against duplicate expected diagnostics is checked in review.

**Why additional diagnostics are forbidden by default.** A diagnostic is an instruction to an author, often to an AI agent, to change a manifest. An engine that reports an error the specification does not define rejects a valid manifest, and one that reports a second, spurious diagnostic beside the right one sends its reader to edit a place that is correct. Both are defects that a lenient comparison would hide, so a case is strict unless it says otherwise. `allowed` exists for one situation: a mistake whose further consequences the specification deliberately leaves open, such as the errors that follow from a reference that does not resolve. A case that uses `allowed` MUST say in its `description` why its list cannot be complete. Diagnostics of severity `info` are left out of the comparison because they are advice that changes nothing about validity, and an engine may offer more of it than the specification names.

### `expression`

An expression case gives one expression with typed inputs and expects its value or its error.

```yaml
formatVersion: 1
id: expression-selftest-expects-value
type: expression
title: "Self-test: an expression case that expects a value"
description: Exercises the case format only.
given:
  language: selftest-language
  expression: "<<not an expression: synthetic text>>"
  variables:
    fictionalCount:
      type:
        type: integer
      value: 3
expect:
  outcome: value
  value:
    selftest: true
  type:
    type: object
    properties:
      selftest:
        type: boolean
    required:
      - selftest
    additionalProperties: false
```

| Field | Required | Meaning |
| --- | --- | --- |
| `given.language` | yes | The identifier of the expression language, in kebab-case. |
| `given.expression` | yes | The text of the expression. |
| `given.form` | no | `expression`, the default: `given.expression` is one expression without `${` and `}`. `manifest-string`: it is a string as written in a manifest, a whole value, a template or a literal. `member`: it is such a string written as the value of a member of an object in a manifest. |
| `given.variables` | no | A map from the name of each variable to its `type` and its `value`, and `valueOutsideType: true` for a value that is deliberately not of its type. |
| `expect.outcome` | yes | `value`, `absent`, `type-error` or `evaluation-error`. |
| `expect.value` | with the outcome `value` | The value the expression evaluates to. |
| `expect.type` | with the outcome `value` or `absent` | The type that type checking assigns to the expression. |
| `expect.code` | with an error outcome | The code of the diagnostic that reports the error. |

The case format does not define an expression language. The language is a field, and the expression is an opaque string that only an engine that knows the language interprets. The identifiers of languages are assigned by the expression-language profile in [`profiles/`](../profiles/README.md) once it is published. By default the expression is given without the `${` and `}` that mark an expression inside a manifest: those belong to manifests, not to the language. A case that tests the embedding itself — a template, an unclosed `${`, a value interpolated into text — sets `form: manifest-string` and gives the string as a manifest holds it; the profile of the language defines how such a string is divided. Its type and value are those of the manifest field that holds it: the string of a template, the value of a whole value.

A `type`, of a variable or of the expected value, is a JSON Schema within the type profile. The `value` of a variable MUST be a value of its `type`, unless the variable has `valueOutsideType: true`, in which case it MUST NOT be: such a case tests how evaluation reports a value that does not match its type, and type checking still uses the `type`. The expected `value` MUST be a value of the expected `type`.

The engine first type-checks the expression in an environment in which each variable has its declared type, without looking at any value, and then, if that succeeds, evaluates it with the given values. The case passes when:

- **`value`**: type checking succeeds, the type it assigns to the expression is equivalent to `expect.type` — each is assignable to the other under the type profile — and evaluation yields a value that is equal to `expect.value`.
- **`absent`**: type checking succeeds, the type it assigns is equivalent to `expect.type` as for `value`, and evaluation yields no value: the member that holds the string is left out of its object.
- **`type-error`**: type checking rejects the expression and reports a diagnostic with the code `expect.code`. This is a static error: the engine MUST report it from the declared types alone, and it would report it whatever the values were.
- **`evaluation-error`**: type checking succeeds, and evaluation with the given values fails and reports a diagnostic with the code `expect.code`. This is a run-time error: it depends on the values.

An engine that reports the right code at the wrong stage fails the case. Only the code of an error is compared: the case passes when one of the diagnostics the engine reports at that stage has the code, whatever else it reports. A pointer is not, because an expression is a string and not a document.

#### Absent values

A whole value that is a plain path and is the value of a member of an object in a manifest may read a field that may be absent, and its value is then **absent**: the member is left out of the object, as if it had not been written ([Plain paths](../profiles/expression-cel.md#plain-paths)). Absent is not a JSON value, and in particular it is not `null`, so `expect.value` cannot state it. A case states it with the outcome `absent`, which has a `type` and no `value`.

Whether a value can be absent depends on where the string stands, so a case that expects `absent` MUST set `form: member`: the string is then the value of a member of an object in a manifest, read as with `manifest-string`, and the exception of the profile for absent fields applies to it. A string of the form `member` that is a template or a literal, or a whole value that is not a plain path, is checked and evaluated as with `manifest-string`; its result is a value or an error, never `absent`. With the forms `expression` and `manifest-string` the position is the whole of a position, in which a field that may be absent is read only after a presence test. The schema cannot relate `expect.outcome` to `given.form`; the tests of the checking tools check the rule for every case of the suite.

#### The type of an empty list

The empty list literal `[]` has the type **empty list**, a list without an element type that has a common type with every list ([Operators and calls](../profiles/expression-cel.md#operators-and-calls)). Its common type with `list(T)` is `list(T)`. The profile converts it to `{type: array, maxItems: 0}`, the schema that admits exactly the empty list, and converts that schema back to it ([From CEL values and types back to JSON](../profiles/expression-cel.md#from-cel-values-and-types-back-to-json)). At an edge, that schema is assignable only to a target array schema that admits the empty array, by [the assignability of arrays](../profiles/assignability.md#arrays): not to one with a positive `minItems`. A case writes the type of an expression whose profile type is the empty list as that schema. A runner compares it with the type its engine assigns as with any other type: the engine's type of an empty list is equivalent to it when each is assignable to the other. An expression whose type is a list with a known element type, such as `input.items.slice(2, 2)`, has that type, even when its value is the empty list.

### `decide`

A decide case gives manifests and the event history of one run, and expects the commands that the interpreter decides on next: `decide(manifests, history) → commands`.

```yaml
formatVersion: 1
id: decide-selftest-ordered-exact
type: decide
title: "Self-test: a decide case with ordered commands that are matched exactly"
description: Exercises the case format only.
given:
  manifests:
    selftest/only.yaml:
      selftestDocument: true
  history:
    - type: selftest.fictional-started
    - type: selftest.fictional-recorded
      position: 1
expect:
  commands:
    - type: selftest.fictional-do
      position: 2
    - type: selftest.fictional-finish
  order: ordered
```

| Field | Required | Meaning |
| --- | --- | --- |
| `given.manifests` | yes | The manifests, at least one; the checker reports an empty map (`PGC005`). |
| `given.packages` | no | The package of each manifest: a map from the name of a package to the names of its manifests. Absent, every manifest is in one package, the package of the process of `run.started`. |
| `given.files` | no | The files the manifests refer to, keyed by their path from the root of the case, as for a [validation case](#validation). Given, it is every such file. |
| `given.history` | yes | The events of the run so far, oldest first. The list MAY be empty. |
| `expect.commands` | yes | Every command that must be emitted, and no other. The list MAY be empty. |
| `expect.order` | yes | `ordered` or `unordered`. |
| `expect.match` | no | `exact` (the default) or `subset`. |

An event and a command are each an object with a `type`, a non-empty string, and any other members, which are its content. The case format does not define the types of events and commands or their content; they are defined in [`semantics/`](../semantics/README.md), and until their schemas are published the format accepts any content.

**Manifests and pins.** The engine gives its interpreter each manifest with the name of its package ([I-DECIDE-1](../semantics/interpreter.md#the-contract)). When the history begins with `run.started`, its pins MUST be what the manifests of the case give: the `process` and every pin that an event or an expected command carries are the package, name, version and [digest](../docs/versioning.md#the-digest-rule) of a manifest of the case, computed from the manifest and the files it refers to; the `pins` hold exactly the resolutions that the run reaches from its process, by the package that writes each reference ([I-RUN-1](../semantics/interpreter.md#run-start)); and a step's `uses`, or the skill of a call of an agent, is the pin of the resolution of its reference. An engine can therefore verify every pin before it runs a case. A case MAY give manifests that the run does not reach, such as a newer version that a run did not pin. The checker computes the pins independently of any command and reports a case whose pins do not match its manifests (`PGC007` to `PGC009`); `pgspec pins` rewrites them ([tools/README.md](../tools/README.md#conformance-cases)). A decide case MAY also assume that its manifests pass static validation ([I-DECIDE-6](../semantics/interpreter.md#the-contract)), and MUST give manifests that do: a process that a static rule rejects belongs in a validation case.

The engine applies its interpreter to the manifests and the history, as a pure function, and produces a list of commands. The case passes when the emitted commands correspond to the expected commands one to one:

- The engine emits exactly as many commands as the case expects. This holds for both values of `match`: a case always lists all commands.
- With `order: ordered`, the first emitted command matches the first expected command, the second the second, and so on. Every case states the order, because whether the order of commands is significant is a property of the behaviour that is tested, and a default would hide the decision.
- With `order: unordered`, there is a way to pair every emitted command with exactly one expected command so that the two of each pair match. A runner MUST find such a pairing if one exists; trying the commands in the order they come is not enough when one emitted command matches several expected ones.

Whether an emitted command matches an expected one is decided by `match`:

- **`exact`**: the two objects are equal.
- **`subset`**: the emitted command contains the expected one. A value *contains* another when both are objects and, for every member of the expected object, the emitted object has a member of that name whose value contains the expected value; or both are arrays of the same length and each item of the emitted array contains the expected item at the same position; or neither is an object or an array and the two are equal. The emitted command may therefore have members that the case does not mention, at any depth, but never fewer items in an array. The `type` is a member like any other and so is always equal.

**Shadow runs.** A history whose `run.started` has `shadow` is that of a [shadow run](../semantics/host/rollouts.md#shadow-runs), and the commands of its interpreter suppress every effect other than reading and calling a model ([H-ROLL-12](../semantics/host/rollouts.md#suppressed-effects)). A decide case that shows this cites `H-ROLL-12`; the case format is unchanged.

`exact` is the default, so that a case is strict unless it says otherwise. `subset` is for a case that pins down the part of a command that its rule determines and leaves the rest to other cases. A case that uses it SHOULD say in its `description` what it leaves unchecked.

### `http`

An http case gives the state of a host of an engine and a sequence of requests to its [control API](../api/README.md), and expects the response to each: `host(state, requests) → responses`. It tests the contract [`api/control-api.openapi.yaml`](../api/control-api.openapi.yaml) and the rules of [`api/README.md`](../api/README.md).

```yaml
formatVersion: 1
id: http-selftest-equal-body
type: http
title: "Self-test: an http case whose response body is compared as JSON data"
description: Exercises the case format only.
given:
  manifests:
    selftest/only.yaml:
      selftestDocument: true
  requests:
    - method: GET
      path: /selftest/fictional
      as: user:selftest
expect:
  responses:
    - status: 200
      headers:
        content-type: application/json
      body:
        match: equal
        value:
          fictional: true
```

| Field | Required | Meaning |
| --- | --- | --- |
| `given.manifests` | no | The manifests the host holds that are not versions of the registry: environments, triggers, connections, policies. Keyed by name, as in a [validation case](#validation). |
| `given.files` | no | The files the manifests refer to, as for a validation case. |
| `given.registry.versions` | no | The versions of the registry: each a `manifest` of a [versioned kind](../docs/versioning.md#identity), its lifecycle `state`, and the `package` that holds it. A version's digest is that of its manifest, by the [digest rule](../docs/versioning.md#the-digest-rule). |
| `given.registry.channelMoves` | no | The moves of channel pointers so far, oldest first: `environment`, `kind`, `name`, `channel`, the version it moved `from` (absent for the first move) and `to`, `at` and `by`. The latest move of each channel is the version the channel of the environment manifest points to; the earlier ones are what a rollback reads. |
| `given.registry.gateResults` | no | The results of gates the host holds, in the order they were obtained: each with the `digest` of the version it is stored against, the `gate`, what the gate measured, the `environment` it ran in — required for `evaluation`, `performance` and `drift` — and `at`. What a result measured depends on its gate: `errors` and `warnings` for `static`; `passRate` for `unit` and `simulation`; `suites`, whether each suite run passed at its own thresholds, for `evaluation`; `highestSeverity` for `security`; `suites`, `latency`, `runs` and `failedRuns` for `performance`; `suite`, `window`, `runs` and `drift`, the drift of each metric as an [exact score](../schemas/common/exact-score.schema.json) ([H-DRIFT-6](../semantics/host/drift.md#drift-and-its-threshold)), for `drift`. A result does not say whether it passed: the policy of each environment decides that at its own thresholds, so that one result can pass one policy and fail another. Each is stored against the digest of a version of `versions`; the checker reports one that is not (`PGC015`). The rules that read them are [H-GATE-1 and H-GATE-2](../semantics/host/lifecycle.md#gate-results). |
| `given.environments` | no | The state of each environment beyond its manifest: its `secrets` by name and its `principals`, and, only where a case must compute something from a secret, such as the signature of a webhook request, the value of that secret in `secretValues`. |
| `given.runs` | no | The runs the host holds, each as its `history`: [events](../schemas/semantics/event.schema.json) of the history, oldest first, as the host recorded them. |
| `given.requests` | yes | The requests, in the order they are sent, at least one. |
| `expect.responses` | yes | The response to each request, in the same order and as many. |

A request has a `method`, a `path` with its query, decoded as the URL of a request is and relative to the base URL of the host — it has no scheme and no authority, and keeps its segments as written, so that neither `//other/runs` nor `/runs/` is the path `/runs` — its `headers` by name in lower case, and its `body`, JSON data sent as `application/json`. A runner MUST send the body as its [canonical JSON](../docs/versioning.md#canonical-json) in UTF-8, so that a case can give a header computed from the exact bytes of the body, such as the HMAC that signs a webhook request ([H-TRIG-13](../semantics/host/triggers.md#webhook)). `as` is the principal the [authentication hook](../api/README.md#authentication) of the host authenticates the request as, a user, `user:<id>`, never a group; a request without `as` is not authenticated. A runner MUST give the host the state of `given` before the first request, send the requests one at a time, each after the response to the one before, and send nothing else to the host. A case does not depend on the time at which it runs: the histories it gives have ended, or wait for something that the requests of the case decide.

`outsideContract` marks a request that deliberately does not validate against the contract, to test how the host answers what the contract does not admit — usually by rejecting it — and names the part that violates it as a JSON pointer into the [request document](../api/README.md#the-request-document): a parameter, such as `/query/limit`, or the body or a place inside it, such as `/body` or `/body/to`. That part violates its schema, is a header field or a parameter the operation does not declare, or is a parameter or a body the operation requires and the request lacks; a body that lacks a required member violates the contract at the object that lacks it. The request MUST fail the contract at that part or inside it and MUST validate everywhere else, so that the rejection a case expects has one cause. Every request without the mark MUST validate against the operation it addresses: its parameters of the path and the query, among them every parameter the operation requires, which it MUST supply, its header fields, each of which the operation declares as a header parameter — except `accept` and `content-type`, which name media types the operation declares, and the header fields that the webhook trigger the request addresses reads: the header its `signature` names, and those its `filter` or its `input` reads, as [H-TRIG-38](../semantics/host/triggers.md#retries-of-an-endpoint) counts them — and its body. The checker of this repository checks all of this, and that every expectation of a response agrees with the response the contract declares for its operation and status (`PGC011` to `PGC013`): a `content-type` the case names is a media type the response declares; a body matcher, which compares JSON data, is given only for a response whose declared and expected media type is JSON; an `equal` body validates against the declared schema; the `example` of a `schema` matcher validates against the matcher's schema and the declared schema, every reference of the matcher's schema resolving to a schema inside it, whether or not validating the example reaches the reference; and a `stream` names at least one event, each of a type of the history, the last a final event, with data whose `equal` value or `schema` example validates against the schema of an event of its type.

**A request can fix the identifier of its run.** A request to `startRun` MAY give `runId`, the identifier the host gives the run it starts. A runner MUST make the host give the run that identifier, by the means its engine has for it, as it gives the host the rest of `given`; it is not part of the request the host receives. Whether a run of a channel with a [canary](../semantics/host/rollouts.md#assignment) runs the version of the channel or the canary version depends on nothing but the identifier of the run ([H-ROLL-3 and H-ROLL-4](../semantics/host/rollouts.md#assignment)), so a case can expect the version only when it fixes the identifier. `runId` is given on no request to another operation; it is the identifier of no run of `given.runs` and of no other request of the case; and a request that gives it comes before every request to `applyManifests`, `applyPackage`, `moveChannel` and `rollBackChannel`, so that the channel it starts through is the one `given` gives. An expected `201` to such a request shows in its body the run it fixes: the `runId` of the `equal` value, or of the `example` of the `schema` matcher, is the identifier the request gives, and its `process.version` is the version the identifier is assigned to by the channel of the environment manifest that the path names, its `process` the complete pin of that version of the registry — package, name, version and digest. A `schema` matcher pins both exactly: it requires `runId` and gives it by `const`, or by an `enum` of that one identifier, and it rejects the example with the other version of the channel and with the pin of every other version of the process in the registry. A request without `runId` leaves the identifier to the host, and with it the version of a run started through a channel whose canary takes more than 0 % and less than 100 % of the runs: an expected `201` to a request to `startRun` without `runId`, through such a channel as `given` gives it and before every request that can move a channel, MUST NOT expect one version, so its matcher is not `equal` with a `process.version` and a `schema` matcher accepts its example with the complete pin of either version of the channel, as the registry gives it. The checker of this repository checks this (`PGC012` for the place of `runId`, `PGC013` for the identifier and the version), computing the assignment independently of the case.

```yaml
given:
  manifests:
    environments/prod.yaml:
      kind: Environment
      spec:
        channels:
          processes:
            sample-intake:
              stable: {version: 1.0.0, canary: {version: 1.1.0, percentage: 50}}
  requests:
    - method: POST
      path: /environments/prod/processes/sample-intake/channels/stable/runs
      as: user:casey.lab
      runId: run-003743    # bucket 4999: the canary
      body: {input: {sampleId: S-000301}}
```

**A request outside the contract is rejected.** A request marked `outsideContract` MUST expect a response with a status of 4xx: `422` when the part it names is the body or lies inside it, `400` when it is a parameter of the path or the query, and a status of 4xx that the case chooses when it is a header field, which the [control API](../api/README.md#bodies-and-schemas) does not fix. A host finds some failures before it validates a request, and answers them with `401`: a request without `as` to an operation behind the [authentication hook](../api/README.md#authentication), and a webhook request whose signature does not verify ([H-TRIG-13](../semantics/host/triggers.md#webhook)). A request that has such a failure as well MUST name it in `earlierFailure`, `authentication` or `signature`, and then MUST expect `401`; a request without `as` to an operation behind the hook that is marked `outsideContract` MUST name `authentication`. `earlierFailure` MUST NOT be given without `outsideContract`. Such a request never counts as a request that succeeds in the [coverage report](COVERAGE.md#operations-of-the-control-api). The checker of this repository checks this (`PGC012` for the marks, `PGC013` for the status).

**Errors follow the catalogue.** An expected response with a status of `400` or more expects an [error body](../api/README.md#errors), and MUST expect at least one diagnostic of severity `error` in it: a `diagnostics` matcher lists one, an `equal` matcher gives one, or a `schema` matcher requires one, which its `example` shows and which the example with every `error` made a `warning` fails. Every diagnostic that an error response expects, whatever its matcher — listed, given in an `equal` body or in the `example` of a `schema` matcher — MUST have a code of the [registry](../schemas/common/diagnostic-codes.json) and, when it gives one, the severity the registry gives that code; a `source` MUST name a manifest of the request body; and a code of the area `A` MUST have no `source`, and the status and, where the [catalogue](../api/README.md#the-catalogue) fixes one, the pointer that the catalogue gives it. The checker of this repository checks this (`PGC013`).

A runner MUST validate every response against the response that the [contract](../api/control-api.openapi.yaml) declares for its operation, its status and its media type — the declared schema of a JSON body, and the media types the response may have — before it applies the matchers of the case; a response that does not validate fails, whatever the matchers say. The matchers add to the contract and never replace it: a `schema` matcher that leaves out a member the declared response requires does not let a body without it pass.

A response passes when:

- it validates against the response the contract declares, as above;
- its status is `status`;
- for every member of `headers`, the response has a header field of that name, compared without regard to case, whose value is the given value; the media type of `content-type` is compared without its parameters. The response MAY have other header fields;
- when `body` is given, the body of the response is JSON data and matches it by its `match`:
  - **`equal`**: the body is equal to `value`, [as JSON data](#comparing-json-values);
  - **`schema`**: the body is valid against `schema`, a JSON Schema 2020-12. It is used where the host chooses part of the body, such as the identifier of a new run or a cursor, and the schema pins down the rest. The schema stands alone: a reference in it resolves only to a place inside it. The matcher carries an `example`, a body that the schema and the declared response both accept, which is never compared with the response: it shows that a body can pass both, so that a matcher that contradicts the contract cannot stand in a case;
  - **`diagnostics`**: the body is an error body, `{"diagnostics": [...]}`, and its diagnostics match `diagnostics` as those of a [validation case](#validation) do: by `code`, `pointer`, `source` and `severity`, never by `message`, with `additionalDiagnostics` (`forbidden` by default) saying whether others may be reported. A pointer without `source` addresses the [request document](../api/README.md#the-request-document).
- when `stream` is given, the body of the response is a stream of server-sent events, of the media type `text/event-stream`, that holds exactly the events of `events`, in their order and no others, and ends after the last: the *n*-th server-sent event of the stream has the name `event` of the *n*-th item, and its data is JSON data that matches the item's `data` as a body matches a body matcher, by `equal` or by `schema`, and validates against the [schema of an event](../schemas/semantics/event.schema.json) of the type `event`, as a body validates against the declared response. A stream with an event more or fewer, in another order or not ending after the last, fails. A stream is the stream of a run: its last event is a final event of the run, `run.completed`, `run.failed` or `run.cancelled`, and the case names `content-type: text/event-stream` in `headers`. A response has `body` or `stream`, not both.

The case passes when every response passes. A case that fails at one response is a failure, whatever the later responses are.

**Secret values are test data.** `secretValues` gives a host the value of a secret of an environment, for the one purpose of letting a case sign a request with it. A real host never holds the value of a secret in its state, and the control API never answers with one: the value exists only so that a runner can give it to the secret store of the host under test, and a host MUST NOT return it in any response. A case gives a value only for a secret it signs with ([RFC 0010](../rfcs/0010-host-rules.md)). A secret, listed in `secrets` or given a value, is in the secret store of its environment, so the environment's manifest MUST have a `secretStore`: an environment without one supplies no secret ([Secret store](../docs/manifests/environment.md#secret-store)). The checker reports any other (`PGC014`).

**Rules a case cites.** An http case names in `rules` the [rules of the host](../semantics/README.md#rule-identifiers) it exercises. Every rule of the host is cited by at least one http case, or is listed in its chapter as a rule that no request shows, with the reason; [`COVERAGE.md`](COVERAGE.md#host-rules) lists both. The rules of evaluation, `H-EVAL-n`, and of drift, `H-DRIFT-n`, are cited by eval cases instead, and the rules of rollouts, `H-ROLL-n`, each by cases of the types that [its chapter](../semantics/host/rollouts.md#which-cases-show-a-rule) gives it — http cases the channel, the assignment and the shadow run, eval cases the verdict of a window of a canary, and decide cases what a shadow run suppresses. A case MUST NOT cite a rule of the host that a case of its type cannot show; the coverage report counts no such citation, and `pgspec generate` fails on one.

**No engine runs these cases yet.** They test a host, and an engine used as a library has none. The result files of this repository list them as `skip`, with the reason. An engine without a host claims conformance [as an engine](#the-scope-of-a-claim), which these cases are not part of; a host claims it with them.

### `eval`

An eval case gives an [evaluation suite](../docs/manifests/eval-suite.md) with everything one run of it needs, and expects what the host makes of it: `host(suite, observations, answers) → score record`. It tests the [rules of evaluation](../semantics/host/evaluation.md). Nothing in it runs a target, a skill or a model: what each run of the target observed and what each call of a metric's skill answered are data of the case.

```yaml
formatVersion: 1
id: eval-selftest-two-records
type: eval
title: "Self-test: an eval case with two records and one metric"
description: Exercises the case format only.
given:
  manifests:
    selftest/only.yaml:
      selftestDocument: true
  environment: selftest-environment
  suite: selftest-suite
  target: 1.0.0
  dataset:
    - id: first
      input: {}
    - id: second
      input: {}
  observations:
    first: {output: {}, path: [], toolCalls: [], latency: 100, tokens: {input: 0, output: 0}, cost: {amount: 1, currency: EUR}}
    second: {output: {}, path: [], toolCalls: [], latency: 300, tokens: {input: 0, output: 0}, cost: {amount: 1, currency: EUR}}
  answers:
    - metric: fictional-metric
      record: first
      output: {score: 1}
    - metric: fictional-metric
      record: second
      error: {type: unavailable}
expect:
  passed: false
  metrics:
    fictional-metric: {score: "0.5", passed: false}
  record:
    latency: {p50: 100ms, p90: 300ms, p95: 300ms, p99: 300ms}
```

| Field | Required | Meaning |
| --- | --- | --- |
| `given.manifests` | yes | The manifests: the suite, every version of its target the case names, the skills of its metrics, the `Environment` it runs in and the connections that environment binds. Keyed by name, as in a [validation case](#validation). |
| `given.files` | no | The files the manifests refer to other than the dataset, as for a validation case: among them the schema files that a type of a manifest refers to. A type is resolved among them as the static gate resolves it ([PGV006](../docs/validation.md#pgv006)), relative to the name of its manifest among `given.manifests`: the output type `$ref: ../types/verdict.schema.json` of the skill `skills/judge.yaml` is the file `types/verdict.schema.json`. |
| `given.environment` | yes | The `metadata.name` of the environment the suite runs in. |
| `given.suite` | yes | The `metadata.name` of the suite that is run. |
| `given.target` | yes | The version of the target that is evaluated, the candidate: a manifest of the case of the kind and name the suite's `target` names, whose version satisfies its range. |
| `given.dataset` | yes | The records of the dataset, in order, at least one, each a [record](../schemas/evals/record.schema.json) whose `input` has the input type of the candidate — the closed empty object for an agent that declares none — and whose `expected`, when it has one, has its output type, as a host requires of a dataset ([PGV110](../docs/validation.md#pgv110)). The file the suite's `dataset` names holds the [canonical JSON](../docs/versioning.md#canonical-json) of each record on a line of its own, followed by a line feed, in this order; the case does not give it in `files`. |
| `given.observations` | yes | The [observation](../schemas/evals/observation.schema.json) of the run of the candidate for each record, by the `id` of the record: one for every record whose run completed or failed, and none for a record of `interrupted`, nor any when `baseline` gives `interrupted`, since the candidate is then not run. The `output` of a run that completed has the output type of the candidate, as every output of a run does. |
| `given.answers` | yes | The answer to each call of the skill of a metric: the `metric`, the `record`, and the `output` the skill returned or the typed `error` of the call — one for every metric and every record whose run completed or failed. For a model-judged metric the output is what the judge's model answered with. |
| `given.interrupted` | no | The records whose run neither completed nor failed, each with how: `not-started`, the run could not be started; `cancelled`, the run was cancelled; `unfinished`, the run had not ended when the run of the suite ended. The run of the suite then fails, with no score record ([H-EVAL-1](../semantics/host/evaluation.md#running-a-suite)). Not with `canary` or `timeline`. |
| `given.histories` | no | The history of the run of some or all of the records whose run completed or failed, by the `id` of the record: the events of the run, from `run.started`, whose `input` is the record's, to `run.completed` or `run.failed`, with the pins its manifests give, as in a [decide case](#decide). The observation of such a record is then the one [H-EVAL-2](../semantics/host/evaluation.md#running-a-suite) derives from the history, with the `cost` the engine accounts for the run, which a history does not hold. |
| `given.baseline` | when the suite has a baseline whose channel points to another version | The `version` the baseline channel of the target points to in the environment, and either the `scores` of every metric in the latest [score record](../schemas/evals/score-record.schema.json) of that version obtained in the environment with a suite of the same digest, or, when the host holds no such record, `interrupted`: how the run of every record of the dataset fails to end in the run of the suite for the baseline version that the host makes first, so that the baseline cannot be obtained and the run of the suite fails ([H-EVAL-11](../semantics/host/evaluation.md#baseline)). |
| `given.canary` | no | Given when the run of the suite is the analysis of one window of the canary of a channel ([H-ROLL-6](../semantics/host/rollouts.md#analysis-of-a-canary)): `channel`, the name of the channel of the environment whose canary is the version `target`. The records of `dataset` are then the runs assigned to the canary that ended in the window, without `expected`, and their observations what their histories recorded; the channel points as the environment manifest gives it, so the `id` of every record is the identifier of a run that [H-ROLL-4](../semantics/host/rollouts.md#assignment) assigns to that canary, with a bucket below its percentage times 100. |
| `given.canary.history` | no | Given when the case gives the clock of the canary rather than one window ([H-ROLL-5](../semantics/host/rollouts.md#analysis-of-a-canary)): `moved`, when the move that gave the channel its canary was carried out; `analyses`, the changes of the canary analysis in force for the environment, in the order of their times, each with its `at` and, as the policy's `canary` member writes it, the analysis in force from then on, or no `canary` when none is; `until`, the time of the clock of the host when the case ends, later than `moved` and than every change; and `runs`, every run assigned to the canary that ended at or after `moved` and before `until`, each the `id` of a record of `dataset`, with the time `at` of its final event. Before the first change no analysis is in force, the first puts one in force, and every change changes what is in force. The policy of the case that applies to the environment is the policy as last applied. The records of `dataset` are then all those runs, and the windows, the runs of each and the analysis it is analysed by are derived by H-ROLL-5; the score record of each window with runs is that of its runs, as H-ROLL-6 says. No time of a history, and no bound of an expected window, is within a leap second. |
| `given.timeline` | no | Given when the case watches the version `target` for [drift](../semantics/host/drift.md): `from`, when the watch began and the first window begins ([H-DRIFT-4](../semantics/host/drift.md#windows)); `until`, the time of the clock of the host when the case ends, later than `from`; and `runs`, the live runs of the version that ended while it was watched, at or after `from` and before `until`, each with its identifier `run`, the `time` of its final event `at`, its `input`, the empty object when it is left out, its `observation`, as [H-EVAL-2](../semantics/host/evaluation.md#running-a-suite) builds it from its history — required of every run when the drift gate names the distribution measure `branches`, `toolCalls` or `tokens`, which read it — whether it was `overridden`, false when it is left out, and, exactly when the run is sampled ([H-DRIFT-12](../semantics/host/drift.md#the-sources)), in `answers` the answer of the skill of every drift metric and no other for the run, by the name of the metric: the `output` it returned or the typed `error` of the call, as an answer of `answers` gives it, from which the score of the run is read by [H-EVAL-4](../semantics/host/evaluation.md#metrics), so that a failed call, and an output that is not valid against the output type of the skill — one without a member the type requires, such as the `explanation` of a judge — score 0. With `reevaluate` true in the drift gate, and only then, `reevaluations` gives the scheduled re-evaluation of every window that ends at or before `until`, in order ([H-DRIFT-13](../semantics/host/drift.md#the-sources)): the `observations` of the runs of the records of the dataset that completed or failed, the `answers` of every drift metric for each, as `answers` gives them for the run of the suite, and the records whose run did not end in `interrupted`, which leave the re-evaluation without scores. No time of a timeline, and no bound of the window of an expected event, is within a leap second, with the second `60`, though the [timestamp](../schemas/common/run.schema.json) admits one: a case gives no table of leap seconds, so whether a window in which a leap second falls lasts its `window` of elapsed time or ends at the time of day it would end at without one is not given by the case, and a time within a leap second cannot be placed among the windows. The run of the suite that the rest of `given` describes is then the latest evaluation of the version in the environment, kept before `from`: its score record, when it passes, is the release baseline ([H-DRIFT-2](../semantics/host/drift.md#what-is-compared)). The policy that applies to the environment has a drift gate on the suite. |
| `given.gate` | no | Given when the case runs a gate of the policy of the environment for the version `target` ([H-EVAL-15](../semantics/host/evaluation.md#the-verdict-and-the-score-record)): `gate`, `evaluation` or `performance`, which the one policy that applies to the environment requires; `earlier`, a result of that gate the host already holds for the version in the environment, by the members `expect.gate` compares; and `suites`, the run of every other suite the gate lists that targets the version, each with its `suite`, `dataset`, `observations`, `answers` and `interrupted`, as for the suite of the case, and without a baseline. Not with `canary` or `timeline`. |
| `expect.passed` | yes | The verdict of the run of the suite, the `passed` of its score record; `false` when the run fails. |
| `expect.metrics` | when the run of the suite has a score record, and only then | The `metrics` of the score record: for every metric its `score`, whether it `passed` and, with a baseline, the `baseline` score and whether it `regressed`. |
| `expect.record` | no | Further members of the score record: `judge`, `cases`, `latency`, `costs`, `runs`, `failedRuns` and `budgets`. The members that hold digests or the time are not among them. |
| `expect.verdict` | with `given.canary`, and only then | What the analysis of the window decides ([H-ROLL-7](../semantics/host/rollouts.md#analysis-of-a-canary)): `promote`, `abort` or `wait`. With `canary.history`, the verdict of the last window of `expect.windows` that has runs, whose score record `passed`, `metrics` and `record` then give. |
| `expect.windows` | with `given.canary.history`, and only then | Every window of the canary that the host analyses up to `history.until`, in the order of their ends ([H-ROLL-5](../semantics/host/rollouts.md#analysis-of-a-canary)): its `window`, with `start` and `end`, compared as instants; its `runs`, the identifiers of its runs in ascending order of the times of their final events and then of their identifiers; and its `verdict`. A window without a run waits. After a window that decides `promote` or `abort`, the canary is moved or removed and no window follows. |
| `expect.gate` | with `given.gate`, and only then | The result the gate stores, by the members that depend neither on digests nor on the time — `gate`; for the evaluation gate `suites`, whether the run of each suite passed; for the performance gate `suites`, the names of the suites in ascending order, and, when every run completed, `latency`, in milliseconds as in a score record, `runs` and `failedRuns` — as `result`, and whether that result `passes` the gate of the policy. |
| `expect.breaches` | with `given.timeline`, and only then | The events [`drift.breached`](../semantics/host/drift.md#the-event) the host records up to `until`, in the order of the ends of their windows and, within one window, of their sources — `evaluation`, `sampling`, `distribution` — each by its `source`, its `window`, with `start` and `end`, and its `runs`; for `evaluation` and `sampling` its `metrics`, every drift metric with its `score`, `baseline`, `drift` and whether it `breached`; for `distribution` its `baseline`, the `start`, the `end` and the `runs` of the baseline window, and its `measures`, every measure the drift gate names with its `distance`, its `maxShift` and whether it `breached`; the empty list when it records none. The members that hold digests or the time of recording, and `maxDrift`, which the policy of the case gives, are not among them. |

A timeline in a case:

```yaml
given:
  # … the manifests, the suite, the version and its evaluation, as above
  timeline:
    from: "2026-03-02T00:00:00Z"
    until: "2026-03-05T00:00:00Z"
    runs:
      - run: run-0001
        at: "2026-03-03T03:00:00Z"
        answers:
          reading-plausible:
            output: {score: 0.9}
      - run: run-0002
        at: "2026-03-03T15:00:00Z"
        answers:
          reading-plausible:
            output: {score: 0.78}
expect:
  passed: true
  metrics:
    reading-plausible: {score: "0.9", passed: true}
  breaches:
    - source: sampling
      window: {start: "2026-03-03T00:00:00Z", end: "2026-03-04T00:00:00Z"}
      runs: 2
      metrics:
        reading-plausible: {score: "0.84", baseline: "0.9", drift: "0.06", breached: true}
```

**What a runner gives the host.** A runner MUST give the host the manifests and files of the case and the dataset file built from `dataset`, and the score record of `baseline`, which it holds as obtained in the environment with the suite as the case gives it; it then asks the host to run the suite for the version `target` in the environment `environment`. The runner MUST NOT let the host run the candidate: it gives the host the observation of each record as that of its run. It MUST answer every call of the skill of a metric with the answer the case gives for that metric and record, and fails the case when the host calls the skill of a metric with another input than the one [H-EVAL-3](../semantics/host/evaluation.md#metrics) gives for the record, calls it twice for one record, or calls a model, a skill or a target otherwise. How a runner arranges this — by the executor and the model provider it gives the host, or by an interface of its engine — is its own; the case fixes what the host is given and what it is asked. With `canary`, the runner asks the host instead to analyse one window of the canary of the channel `canary.channel` of the environment, whose runs are the records with their observations, under the canary analysis of the policy of the case; the suite of the case is then the one suite that analysis runs for the canary. With `canary.history`, the runner instead gives the host the environment with the canary set at `moved`, applies the policy at the time of each change of `analyses` with that `canary` member, or without one, gives each run of `runs` as a run assigned to the canary through the channel whose final event has the time `at`, with the observation of its record, and lets the clock of the host reach `until`; a window that ends at `until` or earlier has ended within the case and the host analyses it, and one that ends later is not analysed. The host need not call the metrics of a run of no analysed window, and the runner answers the calls it makes. With `timeline`, the runner first asks the host to run the suite as above, as the latest evaluation of the version in the environment; it then gives the host the environment as watching the version from `from`, and each run of `timeline` as a live run of the version in the environment, started with its `input`, whose history gives its `observation` by H-EVAL-2 when the run gives one, has an event `agent.approval-denied` exactly when the run is `overridden`, and ends with `run.completed`, or `run.failed` when its observation has an `error`, at the time `at`; it MUST answer every call of the skill of a drift metric for such a run with the answer the run gives for that metric, its `output` or its `error`, whatever the input of the call, and fails the case when the host calls a drift metric for a run that gives no `answers`, which is not sampled; at the end of the *i*-th window it gives the host the observations of the *i*-th scheduled re-evaluation as the runs of its records, makes the runs of its `interrupted` records fail to end as for `interrupted`, and answers the calls of the drift metrics with its answers; and lets the clock of the host reach `until`. A window that ends at `until` or earlier has ended within the case: the host analyses it, and records the event it gives, before the case ends; a window that ends after `until` is not analysed ([H-DRIFT-4](../semantics/host/drift.md#windows)). With `interrupted`, the runner makes the run of each record it names fail to end as it says — it refuses the start, cancels the run, or ends the run of the suite while the run of the record waits — and gives the host the observation of every other record as above; the host need not call the metrics of the other records, and the runner answers the calls it makes. With `baseline.interrupted`, the runner holds no score record of the baseline version and makes the run of every record fail to end so in the run of the suite for that version, and fails the case when the host then runs the candidate. With `histories`, the runner gives the host the history of each record it names as that of the run of the record, and the `cost` of its observation as the cost the engine accounts for the run, in place of the observation, and fails the case when the observation the host passes to a metric is not the one `observations` gives. With `gate`, the runner gives the host `earlier`, when the case gives it, as a result of the gate stored against the digest of `target` in the environment before, and asks the host to run that gate for the version `target` in the environment rather than the suite alone; it gives the host the dataset files of the further suites of `gate.suites`, and the observations and answers of their records, as it does for the suite of the case.

**Scores are exact text.** Every score of a case and of a score record is an [exact score](../schemas/common/exact-score.schema.json), a text: `0`, `1`, a decimal fraction without a trailing zero, or a fraction in lowest terms such as `1/3`. A JSON number cannot hold the mean of 1, 0 and 0, and one rounded to the nearest binary fraction would make an expected score depend on the arithmetic of an engine, and a comparison with a threshold ambiguous at its edge. Each value has exactly one such text ([H-EVAL-6](../semantics/host/evaluation.md#scores)), so scores are compared as strings, with no tolerance. The latencies of a score record are written in milliseconds alone, such as `2210ms`, for the same reason.

When `expect.metrics` is not given, the run of the suite fails: the case passes when the host keeps no score record of it and, with `gate`, stores the result `expect.gate` gives. Otherwise the case passes when the run of the suite has a score record and:

- its `passed` is `expect.passed`;
- its `metrics` is [equal](#comparing-json-values) to `expect.metrics`;
- for every member of `expect.record`, the member of that name of the score record is equal to it;
- with `canary`, the analysis decides `expect.verdict`;
- with `canary.history`, the windows the host analyses up to `until` are, in order, those of `expect.windows`: the same number, and for each the same instants, the same runs in the same order and the same verdict;
- with `gate`, the host stores, as the latest result of the gate for the version in the environment, a result whose members are [equal](#comparing-json-values) to those of `expect.gate.result`, and that result passes the gate of the policy exactly when `expect.gate.passes` is true;
- with `timeline`, the events `drift.breached` that the host recorded up to `until` are, in order, those of `expect.breaches`: the same number, and for each the same `source` and `runs`, [equal](#comparing-json-values) `metrics` and `measures`, a `window` whose `start` and `end` are the same instants, compared as instants and not as text, and for `distribution` a `baseline` whose `start` and `end` are the same instants and whose `runs` is the same.

**What the checker of this repository checks.** The schema cannot relate the members of `given` to each other or the expectation to them. `pgspec evals` checks every eval case of the suite: that `environment`, `suite` and `target` name manifests of the case, that every reference of the candidate, and of every process and agent one leads to, resolves among the manifests of the case to a manifest of a kind its place takes ([PGV015](../docs/validation.md#pgv015), [PGV016](../docs/validation.md#pgv016)), as a host that runs it requires, that every identifier in the `path` of an observation of a process, of a record, of a live run of a timeline or of a record of a scheduled re-evaluation, is a step of the candidate, that the skill of every metric and the version the baseline channel points to are manifests of the case, that the output type of the skill of every metric can be used, every reference in it resolving among `files` to a file that is a JSON Schema as a whole and to a place in it that is a schema, that the `input` of every record has the input type of the candidate and its `expected` and the `output` of every completed run the output type of the candidate, those types resolved among `files` as well, that the skill of every model-judged metric is a prompt skill and the suite then has a `judge` ([PGV111](../docs/validation.md#pgv111), [PGV112](../docs/validation.md#pgv112)), that the judge connection of the suite, when it has one, is bound in the environment to a connection of the case of the type `model-provider` ([PGV047](../docs/validation.md#pgv047)), that every manifest is valid under the schema of its kind, that there is an observation for every record and for no other, each with exactly one of `output` and `error`, that there is exactly one answer, with exactly one of `output` and `error`, for every metric and every record, and that `baseline` is given exactly when it is needed, names the version the channel points to and gives exactly one of `scores` and `interrupted`, the latter naming every record (`PGC016`); that `interrupted` names records of the dataset, that the observations and the answers are those of the records whose run completed or failed, none when `baseline` gives `interrupted`, and that a run of the suite that fails so is given with neither `canary` nor `timeline`; that every history of `histories` is of a record whose run completed or failed, begins with `run.started` with the input of the record, ends with its last event as its observation does, and pairs every `agent.tool-call-completed` with its request (`PGC016`) — an `agent.tool-call-failed` without one is a rejected call, which gives no tool call —, with the pins its manifests give, as in a decide case (`PGC007` to `PGC009`); with `gate`, that `expect.gate` is given, and only then, that the case gives neither `canary` nor `timeline`, that exactly one policy of the case applies to the environment and requires the gate, that the suites it lists that target the version are exactly the suite of the case and those of `gate.suites`, each of which holds together as the suite of a case does and has no baseline, and that `earlier` is a result of the same gate (`PGC016`); with `canary`, that `verdict` is given, and only then, that the channel has a canary of the version `target`, that exactly one policy of the case applies to the environment and has a canary analysis listing the suite, whose `window` is greater than zero ([PGV085](../docs/validation.md#pgv085)), whose every suite is a manifest of the case and none but the suite of the case targets the canary, and that no record has `expected`, and that the bucket of the `id` of every record assigns it to the canary at the percentage of the channel ([H-ROLL-4](../semantics/host/rollouts.md#assignment)); with `canary.history`, that `expect.windows` is given, and only then, that `until` is later than `moved`, that the changes of the analysis are in the order of their times and before `until`, that the first puts an analysis in force and each changes what is in force, that every analysis it puts in force has a window greater than zero and lists the suite, that the one policy of the environment has the `canary` member of the last change, that the runs of the history are the records of the dataset, each given once and ended at or after `moved` and before `until`, that no time is within a leap second, that no run ended after a window that promoted or aborted the canary, and that a window the host analyses has a run (`PGC016`); with `timeline`, that `breaches` is given, and only then, that the case gives no `canary`, that exactly one policy of the case applies to the environment and has a drift gate whose suite is the suite of the case, whose metrics are metrics of it and whose `window` is greater than zero, that the version `target` is the version or the canary version of a channel of the environment and, when it is the canary version of channels and the version of none, that every run of the timeline is assigned to one of those canaries by its bucket, that `until` is later than `from`, that every run of the timeline is unique, ended at or after `from` and before `until`, and gives an answer of every drift metric and of no other, each with exactly one of `output` and `error`, when it is sampled and none when it is not, an `observation` when the drift gate names `branches`, `toolCalls` or `tokens`, and an `input` that has the input type of the version, that `reevaluations` is given only when the drift gate re-evaluates, then with one re-evaluation for each window that ends at or before `until`, each with an observation of every record whose run ended and an answer of every drift metric for each and of no other metric, and that no time of the timeline and no bound of an expected window is within a leap second (`PGC016`); that the case cites at least one rule of evaluation and only rules of evaluation or, in a case with `canary`, of rollouts that an eval case can show or, in a case with `timeline`, of drift that are defined (`PGC017`); that every score is an exact score in its one form (`PGC018`); and, computing the score record from the given data by the [rules of evaluation](../semantics/host/evaluation.md) independently of the case, that the expectation — no score record, `passed` false and neither `metrics` nor `record` when the run of the suite fails — the observation that [H-EVAL-2](../semantics/host/evaluation.md#running-a-suite) derives from each history but its cost, the result of the gate and whether it passes the policy by [H-EVAL-15](../semantics/host/evaluation.md#the-verdict-and-the-score-record), the verdict that [H-ROLL-7](../semantics/host/rollouts.md#analysis-of-a-canary) gives from that score record, the windows that [H-ROLL-5](../semantics/host/rollouts.md#analysis-of-a-canary) derives from a canary history, with the runs and the verdict of each, and the events that the [rules of drift](../semantics/host/drift.md) give for the timeline with that score record as the release baseline when it passed — from the sampled runs, the scheduled re-evaluations and the distribution measures, each with exact arithmetic — are what those rules give (`PGC019`). For a metric of the informative [standard library](../library/README.md), whose skill names the adapter `std/metric`, it also checks that the skill is the one the library holds and that every answer the case records with an `output` is the one the definition of the metric gives for the record and its observation (`PGC020`): the answer is data of the case, and this keeps it the answer an engine that offers the library would give.

**Rules a case cites.** An eval case names in `rules` the rules of evaluation, `H-EVAL-n`, it exercises, a case with `canary` also the rules of rollouts, `H-ROLL-n`, that an eval case [can show](../semantics/host/rollouts.md#which-cases-show-a-rule), and a case with `timeline` also the rules of drift, `H-DRIFT-n`. Every rule of evaluation is cited by at least one eval case that shows it; every rule of drift is too, or is listed in its chapter as a rule that no case shows, with the reason; [`COVERAGE.md`](COVERAGE.md#host-rules) lists both.

**No engine runs these cases yet.** They test a host that runs suites. The result files of this repository list them as `skip`, with the reason. They count towards every claim, [as an engine](#the-scope-of-a-claim) and as a host.

### Types that are not active

A case of a type that is not listed above is rejected by the schema: `type` accepts the active types only, so nobody can add a case whose `given` and `expect` nobody has specified. Activating a type means changing the schema, which is a change to the case format and needs [an RFC](../rfcs/README.md#when-an-rfc-is-required): `http` was activated by [RFC 0009](../rfcs/0009-control-api.md) and `eval`, reserved until then, by [RFC 0011](../rfcs/0011-evaluation.md). [`examples/invalid/conformance-case/`](../examples/invalid/conformance-case) holds a case of an unknown type, with the diagnostics it is rejected with.

### Generated cases

The cases whose `id` begins with `validation-assignability-` are generated, by the tools of this repository, from the pairs of schemas that the [assignability](../profiles/assignability.md#test-pairs) algorithm was built against. Each puts one pair on an edge whose two sides are types and nothing else — the input type of an agent and the input type of its input guardrail — and expects no diagnostic when the algorithm answers "assignable" and `PGV021` otherwise. They are cases of the suite like any other; the prefix is reserved for them, and they are changed by changing the pairs and generating them again.

### Cases the checker of this repository executes

The checker of this repository is not an engine, but it validates documents against their schemas. It implements no static rule, so it executes only the validation cases of the suite that schema validation alone decides, schema-level for short: a case that gives only manifests, cites in `rules` no rule beyond the codes of the area `S`, and each of whose manifests violates the schema of its `kind`, or the [envelope](../schemas/common/envelope.schema.json) when the document is not an object or names no kind. A manifest that violates its schema takes part in no other rule ([How the rules are applied](../docs/validation.md#how-the-rules-are-applied)), so the checker can compare what it reports with the expectation by the rules above. Which cases are executed depends on what they give and cite, never on what they expect: a case with a manifest that is valid under its schema depends on the static rules and awaits an engine, whether it expects validity or a diagnostic. Every other case awaits an engine. The checker writes its result to [`results/schema-level.json`](results/schema-level.json), in the result format, with every other case as `skip` and its reason; the file is not a claim of conformance.

## Self-tests

[`selftest/`](selftest) holds two cases for each active type, plus three: one for the context a validation case can give, one for the `expected` member of a diagnostic, and one for an expression case that expects an absent value. They test the case format: that the schema accepts what this document describes, in every variant. They are **not part of the suite**, and an engine does not run them:

- Their content is synthetic. The documents under `manifests` are not manifests of any kind, the expression language `selftest-language` does not exist, the event and command types beginning with `selftest.` are not part of the specification, the paths of the requests of http self-tests address no operation of the control API, the suites, environments, metrics and versions that eval self-tests name are not among their manifests, and the diagnostic codes are codes of the area `Z`, which [mean nothing](../docs/conventions.md#codes).
- Their expectations are arbitrary. No engine could produce them, and none is asked to.

A runner MAY use the self-tests to test its own reading of the format. It MUST NOT count them in a result file. The suite is the content of `cases/` and nothing else.

### Independent expectations for the http cases

[`selftest/http/independent/`](selftest/http/independent) is the exception to the synthetic content: its sequences are http cases written from the [control API](../api/README.md) and the [rules of a host](../semantics/host/lifecycle.md) alone, without reading the cases of the suite, and then compared with them; [its README](selftest/http/independent/README.md) holds the comparison. Their manifests, requests and expectations are real, so the checker checks them against the contract as it checks the http cases of the suite (`PGC011` to `PGC015`). They are still not part of the suite: a runner MUST NOT count them in a result file, and the coverage report does not list them.

### Independent expectations for evaluation, rollouts and drift

[`selftest/eval/independent/`](selftest/eval/independent) is a second exception: its scenarios were written from the [rules of evaluation](../semantics/host/evaluation.md), of [canaries and shadow runs](../semantics/host/rollouts.md) and of [drift](../semantics/host/drift.md) alone, without reading the eval cases of the suite, its canary and shadow cases, or the computation of the checker, and then compared with them; [its README](selftest/eval/independent/README.md) holds the comparison. Most are eval cases; the assignment of runs to a canary is shown by http sequences and the suppression of an effect in a shadow run by a decide case, each named after its type. `pgspec evals` checks the eval scenarios as it checks the eval cases of the suite (`PGC016` to `PGC020`) and reports a directory without one, and `pgspec api` checks the http sequences as independent http sequences. They are not part of the suite: a runner MUST NOT count them in a result file, and the coverage report does not list them.

## Running the suite and reporting the result

A runner runs every case of the suite of one release of the specification and writes one result file. The file MUST validate against [`result.schema.json`](result.schema.json).

```json
{
  "formatVersion": 1,
  "engine": {
    "name": "example-engine",
    "version": "0.3.1"
  },
  "specVersion": "0.1.0",
  "cases": [
    {
      "id": "validation-example-first",
      "outcome": "pass"
    }
  ],
  "totals": {
    "cases": 1,
    "pass": 1,
    "fail": 0,
    "skip": 0,
    "error": 0
  }
}
```

| Field | Required | Meaning |
| --- | --- | --- |
| `formatVersion` | yes | The version of the result format, the integer `1`. |
| `engine.name`, `engine.version` | yes | The engine that was tested and its version. The version is written in the engine's own versioning scheme, which the result format does not constrain. |
| `specVersion` | yes | The [version of the specification](../docs/conventions.md#versioning) whose suite was run. It MUST be a version in the grammar of [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html): `1.2.3-01` is not one, because a numeric pre-release identifier has no leading zero, while `1.2.3-0`, `1.2.3-01a` and `1.2.3+01` are. |
| `cases` | yes | One entry for every case of the suite, with the `id` of the case and its `outcome`. |
| `totals` | yes | The number of entries, and the number with each outcome. |

Every case of the suite has exactly one entry, with one of four outcomes:

| Outcome | Meaning | Further fields |
| --- | --- | --- |
| `pass` | The engine produced what the case expects, by the comparison rules of the case type. | None. |
| `fail` | The engine ran the case and produced something else. | `actual` (required): what the engine produced. `message` (optional): where it differs. |
| `skip` | The runner did not run the case. | `reason` (required): why. |
| `error` | There was no output to compare: the engine or the runner crashed or timed out, or the runner could not read the case. | `message` (required): what went wrong. |

A `skip` records that a case was not run and why. The `reason` is for a human reader; it explains the skip and never excuses it: a skipped case of a claim [counts against conformance](#claiming-conformance) like a failed one, whatever the reason.

`actual` holds what the engine produced, in the shape of the `expect` of the case, so that a reader can put the two side by side: for a validation case an object with the `outcome` and the reported `diagnostics`, each as a [diagnostic](../docs/conventions.md#diagnostics); for an expression case the `outcome` with the `value` and `type`, or with the `code`; for a decide case an object with the emitted `commands`; for an http case an object with the `responses`, each with the `status`, the `headers` the case names and the `body` as JSON data, or without `body` when the body is not JSON, and, for a stream of events, the `stream` with its `events`, each with its `event` and its `data` as JSON data; for an eval case the score record, without the members that hold digests or the time. The schema does not constrain it.

The numbers in `totals` MUST be the numbers of entries in `cases`: `totals.cases` is the number of entries and equals the sum of the other four. The schema cannot express this. A reader of a result file MUST count the entries itself and MUST treat a file whose totals disagree with its entries as invalid.

## Claiming conformance

An engine **conforms to a version of the specification** when it passes every case of that version in the scope of its claim. Every case of a type listed as active in this document is an **active case**; the active cases of the types in the [scope of the claim](#the-scope-of-a-claim) are the **cases of the claim**. A claim rests on two separate things: the result file **lists** every active case of the release, whatever the scope, and the runner **ran** every case of the claim, each of which passed. Precisely, an engine MAY claim conformance to a version only if all of the following hold:

1. **Listing.** The result file has exactly one entry for every active case in `cases/` as that version of the specification contains them, unchanged, and no entry for anything else. This holds for every scope: an active case outside the claim is listed as well, with any outcome, such as `skip` with the reason it was not run.
2. **Running within the scope.** The runner ran every case of the claim, unchanged, against the version of the engine that the claim names, and the entry of every case of the claim has the outcome `pass`: none of them has the outcome `fail`, `skip` or `error`. Nothing is required of the outcome of an active case outside the claim, and the runner need not run it.
3. The engine did not recognise the cases. An engine MUST NOT produce the expected output of a case by identifying the case, by its `id`, its content or otherwise, instead of by implementing the behaviour.
4. The claim names the version of the specification, the version of the engine and its scope, and is published together with the result file.

That is: every active case listed, and 100 % of the cases of the claim run and passed, with no exception. A case of the claim that was skipped is a case that did not pass, whatever the `reason` its entry gives: an engine with a skipped case of its claim does not conform, and reports its result as [partial conformance](#partial-conformance). A result file that lacks the entry of an active case does not meet the first condition for any scope, even when the case is outside the claim.

For example, take a result file of version 0.3.0 whose every `validation`, `expression`, `decide` and `eval` case has the outcome `pass` and whose every `http` case has the outcome `skip`. It lists every active case and passes every case of the scope as an engine, so the engine conforms to 0.3.0 as an engine; it does not conform as a host, whose cases include the skipped `http` cases. The same file without the entry of one `http` case conforms in neither scope: it no longer lists every active case.

**No optional features.** The specification has no optional parts. A case cannot be marked as optional, and a result file cannot declare a part of the specification unsupported: the formats have no fields for either, and within a scope every case of the claim counts towards conformance in the same way. The [scopes](#the-scope-of-a-claim) are fixed by this document and are not optional features: a case outside the scope of a claim is still listed, and every case of the claim is still required. A policy for optional features, if one is ever needed, changes what an engine must do and the format of cases and results, and therefore requires [an RFC](../rfcs/README.md#when-an-rfc-is-required); until one is accepted, a runner MUST NOT treat any active case as optional.

### The scope of a claim

A claim has one of two scopes, and no other:

- **As an engine.** The cases of every active type except `http`: `validation`, `expression`, `decide` and `eval`. An engine used as a library has no HTTP interface, so the `http` cases are not cases of its claim; its result file still lists them, as the first condition of [Claiming conformance](#claiming-conformance) requires — as `skip` with the reason when its runner does not run them.
- **As a host.** The cases of every active type, `http` included: an engine together with the host that serves [the control API](../api/README.md).

The claim names its scope: "conforms to version 0.3.0 as an engine". A claim with no scope is a claim as a host. The scopes are fixed by this document; an engine cannot claim a scope of its own, such as one case type or a selection of cases.

A claim is made for one version of the specification. Passing the suite of one version says nothing about another.

While the suite of a version has no cases, there is nothing to pass, and an engine MUST NOT claim conformance to that version.

### Partial conformance

An engine that does not meet all of the conditions above does not conform, and MUST NOT be described as conforming, conformant or compliant, with or without a qualifier such as "mostly".

It MAY report **partial conformance**, and then MUST report it in this form: the version of the specification, the version of the engine, its scope, the number of cases of the claim with the outcome `pass` and the number of cases of the claim — "passes 212 of 240 cases of version 0.4.0 as an engine" — published together with the result file, which names every case that did not pass. A case of the claim with the outcome `skip` is one of the cases that did not pass: it is counted among the cases of the claim and not among the passes. The numbers MAY be broken down by case type. No unit of conformance is defined other than the two [scopes](#the-scope-of-a-claim): there is no conformance to one case type or to a selection of cases.

## Changing the format or a case

Changing the case format, the result format or the expected result of an existing case needs [an RFC](../rfcs/README.md#when-an-rfc-is-required) and is, in most cases, a [breaking change](../docs/conventions.md#conformance-suite). Adding a case for behaviour that is already specified needs neither.
