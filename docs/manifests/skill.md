# Skill

A `Skill` is a reusable, typed unit of work: it takes an input of a declared type, returns an output of a declared type, declares every effect it can have in the world and the connections it needs, and has exactly one implementation. Processes call skills from their steps, agents call them as tools, and composite skills chain them.

The schema is [`schemas/skill.schema.json`](../../schemas/skill.schema.json). The chapter builds on the [shared definitions](common.md) and is normative: the key words MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT, SHOULD, SHOULD NOT, RECOMMENDED, NOT RECOMMENDED, MAY and OPTIONAL are to be interpreted as described in BCP 14 ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) when, and only when, they appear in all capitals.

The examples come from the laboratory of the shared chapter. More are in [`examples/valid/skill/`](../../examples/valid/skill) and [`examples/invalid/skill/`](../../examples/invalid/skill).

## Contents

- [The manifest](#the-manifest)
- [Input and output](#input-and-output)
- [Effects](#effects)
- [Connections](#connections)
- [Implementations](#implementations)
- [Models](#models)
- [Agents and processes as skills](#agents-and-processes-as-skills)
- [Static rules](#static-rules)

## The manifest

```yaml
apiVersion: processgrid/v1alpha1
kind: Skill
metadata:
  name: weigh-sample
  version: 1.2.0
spec:
  description: Weighs a received sample on the bench balance and returns its mass in grams.
  input:
    type: object
    properties:
      sampleId:
        type: string
        pattern: "^S-[0-9]{6}$"
    required:
      - sampleId
    additionalProperties: false
  output:
    $ref: types/sample.schema.json#/$defs/WeighedSample
  effects:
    - network.read
    - lab-instruments/balance.read
  connections:
    balance: lab-instruments/balance
  implementation:
    kind: code
    runtime: python
    function: weigh_sample
    source:
      file: ../src/lab_skills/weighing.py
```

A skill is a versioned kind: its `metadata` is [versioned metadata](common.md#metadata), and `metadata.name` with `metadata.version` identify it.

| Member of `spec` | Required | Meaning |
| --- | --- | --- |
| `description` | yes | What the skill does, when to use it and what it returns: a non-empty string of at most 4096 characters. |
| `input` | no | The [type](common.md#types) of the input. |
| `output` | yes | The type of the output. |
| `effects` | yes | The [effects](common.md#effects) the skill can have, each at most once; `[]` for a skill that only computes. |
| `connections` | no | The connections the skill needs, from a local name to a connection type. |
| `implementation` | yes | Exactly one implementation, chosen by its `kind`. |

`spec.description` is written for whoever decides whether to call the skill, a person or a model: an agent gives it to its model as the description of the skill. `metadata.description` says what the manifest is for and has no effect; the two MAY differ.

## Input and output

`input` and `output` are type positions. Every skill has an output type. A skill whose `input` is left out takes no input: its input type is the closed, empty object, `{"type": "object", "additionalProperties": false}`, and a caller passes `{}`.

An engine MUST validate the input against the input type before the implementation runs, and the output against the output type before it is returned; a value that is not valid fails the call. How a failure is reported is defined by the execution semantics.

## Effects

`effects` lists every effect the skill can have, by the rules of [Effects](common.md#effects): each is a core effect or an effect of a package available to the skill. The list is part of the contract of the skill. An environment allows or denies effects, and the policy of an agent can require a person's approval before a skill with a given effect runs; both look at this list and nothing else, so a skill MUST NOT do what an effect it does not list covers.

## Connections

A skill that talks to an external system names the connection it needs, not the system: `connections` maps a **local name**, chosen by the author of the skill and written as a [name](common.md#names), to the name of a **connection type**. A [connection type](connection.md#connection-types) is either the built-in type `model-provider` or a type that a package declares, written `<package>/<name>` ([schema](../../schemas/common/connection-type.schema.json)).

```yaml
connections:
  lims: lab-records/lims
  classifier: model-provider
```

The implementation refers to a connection by its local name. Which `Connection` manifest a local name stands for is not decided by the skill: it is bound where the skill is used, by the environment it runs in or, inside a composite skill, by the element that calls it ([Composite](#composite)). The bound connection MUST be of the type the skill names.

## Implementations

`implementation` is an object whose member `kind` selects one of four implementations: `code`, `composite`, `prompt` and `remote`. A skill has exactly one. The schema rejects a skill without an implementation, and an implementation that has the members of another kind, since each is a closed object.

### Code

A function written in the language of an engine. Its code is either files of the package or an artifact outside it, and either way it is part of what the skill is: the [digest](../versioning.md#the-digest-rule) of the skill covers the bytes of the code, so that a run that pins the skill pins its code too.

```yaml
implementation:
  kind: code
  runtime: python
  function: weigh_sample
  source:
    file: ../src/lab_skills/weighing.py
    include:
      - file: ../src/lab_skills/__init__.py
      - file: ../src/lab_skills/units.py
```

```yaml
implementation:
  kind: code
  runtime: typescript
  function: readTemperature
  artifact:
    digest: sha256:5e0c1b7a9d3f2e4c6a8b0d2f4e6a8c0b2d4f6e8a0c2e4b6d8f0a2c4e6b8d0f2a
    name: "@lab/cold-room-skills"
    version: 3.1.0
    module: "@lab/cold-room-skills/temperature"
```

| Member | Required | Meaning |
| --- | --- | --- |
| `runtime` | yes | `python`, `typescript`, `dotnet` or `java`. |
| `function` | yes | The function: names of letters, digits, `_` and `$`, each beginning with a letter, `_` or `$`, separated by `.` or `+`, at most 512 characters. What it names depends on the runtime. |
| `source` | one of `source` and `artifact` | The code as files of the package. |
| `artifact` | one of `source` and `artifact` | The code as an artifact outside the package. |

A code implementation MUST have exactly one of `source` and `artifact` ([PGV119](../validation.md#pgv119)).

**Source.** `source.file` is the **entry module**, the file of the package that holds or exports the function, written as the path of a [file reference](common.md#file-references): relative to the directory of the manifest. `source.include` lists, as file references, every other file of the package that the code loads, such as the modules the entry module imports, each once. The entry module and every included file are files the skill refers to, and enter its digest by their bytes as [the digest rule](../versioning.md#the-digest-document) says. An implementation that loads a file of the package that is neither its entry module nor listed in `include` does not conform to this specification.

**Artifact.** `artifact` names code that is not a file of the package, such as a distribution published to the package registry of the runtime:

| Member of `artifact` | Required | Meaning |
| --- | --- | --- |
| `digest` | yes | `sha256:` and the SHA-256 hash, in lower-case hexadecimal, of the exact bytes of the artifact file, which the table below names for each runtime. |
| `name` | yes | The name of the artifact in the package ecosystem of its runtime. |
| `version` | yes | The version of the artifact, as its ecosystem writes it. |
| `module` | for `python` and `typescript` | The entry module inside the artifact; MUST be given for the runtimes that have modules and MUST NOT be given for the others ([PGV120](../validation.md#pgv120)). |

`name` and `version` locate the artifact; where it is fetched from is outside this specification. The digest identifies it: the digest is part of the data of the manifest, so it enters the digest of the skill, and two artifacts with other content can never stand for the same skill.

**What `function` names, and what the code is**, for each runtime:

| Runtime | `function` | Example | `source.file` and `include` | The artifact file that `artifact.digest` covers | `artifact.module` |
| --- | --- | --- | --- | --- | --- |
| `python` | The qualified name of a function in the entry module: a function defined at its top level, or a static method of a class written `<class>.<method>`. | `weigh_sample`, `Converter.convert` | Python source files: the entry module and the modules of the package it imports. | The wheel (`.whl`) of the distribution `name` at `version`. | The dotted path of the entry module, `lab_skills.weighing`. |
| `typescript` | The name of an export of the entry module. The runtime runs JavaScript and TypeScript alike. | `readTemperature` | JavaScript or TypeScript modules: the entry module and the modules of the package it imports. | The package tarball (`.tgz`) of the npm package `name` at `version`, as the registry serves it. | The specifier by which the entry module is imported, `@lab/cold-room-skills/temperature`. |
| `dotnet` | The full name of a type, `.` and the name of a public static method of the type; a nested type is written with `+`. | `Lab.Skills.Weighing.WeighSample`, `Lab.Skills.Labels+Printer.PrintAliquotLabel` | Assemblies (`.dll`): the one that defines the type and the assemblies of the package it loads. | The NuGet package (`.nupkg`) `name` at `version`. | Not given. |
| `java` | The binary name of a class, `.` and the name of a public static method of the class; a nested class is written with `$`. | `example.lab.skills.Weighing.weighSample` | JAR files: the one that holds the class and the JAR files of the package it loads. | The JAR file of the Maven artifact `name`, written `<groupId>:<artifactId>`, at `version`. | Not given. |

`function` MUST have the form its runtime requires ([PGV090](../validation.md#pgv090)): for `python` names separated by `.`; for `typescript` one name; for `dotnet` at least a type and a method, separated by `.`, with `+` only between types; for `java` at least a class and a method, separated by `.`. Whether the function exists in the code is not a static rule: it is known only once the code is loaded, and it is checked then, as below.

**What the digest does not cover.** The digest covers the code that `source` or `artifact` names. It does not cover the runtime itself, its standard library, or libraries that the runtime resolves from outside the package and the artifact, such as the dependencies an artifact declares; an author who needs them pinned ships them inside the artifact, or as files of the package listed in `include`.

**Verification before delivery.** Before an executor runs a code skill for an invocation, it MUST verify the code against the pinned skill: for `source`, that the bytes of the entry module and of every included file have the file digests that the digest of the pinned skill covers; for `artifact`, that the bytes of the artifact file it loads have `artifact.digest`. It MUST then find the function that `function` names in the verified code. When a verification fails or the function is not found, the executor MUST NOT run the code, and the attempt fails with the error type `execution-failed`.

How an engine passes the input, the connections and the idempotency key of the call to the function, and how the function returns its output, is defined by each engine for its language; the value of the input and of the output are those of the skill.

### Composite

A chain of other skills. The elements run in the order in which they are listed, each exactly once, and each waits for the one before it. There are no conditions, loops or handlers of errors in a chain: a failure of an element is a failure of the skill. A process is for anything more.

```yaml
implementation:
  kind: composite
  steps:
    - id: register
      uses: register-sample@^2.1
      with:
        sampleId: ${ input.sampleId }
        note: Received from ${ input.origin }
    - id: weigh
      uses: weigh-sample@~1.2
      with: ${ steps.register.output }
      connections:
        balance: bench-balance
  result: "${ {'sampleId': input.sampleId, 'grams': steps.weigh.output.grams} }"
```

| Member | Required | Meaning |
| --- | --- | --- |
| `steps` | yes | The elements, at least one. |
| `steps[].id` | yes | The identifier of the element, `^[a-z][a-zA-Z0-9]*$`, at most 63 characters, so that `steps.<id>.output` is always a field selection. |
| `steps[].uses` | yes | The skill the element calls, as a [reference](common.md#references-to-manifests) `name@range`. |
| `steps[].with` | no | The input of the called skill. |
| `steps[].connections` | no | A map from a local name of the called skill to a local name of this skill. |
| `result` | yes | An [expression](common.md#expressions-templates-and-plain-paths), a whole value, whose value is the output of the skill. |

**The input of an element.** `with` is either one whole-value expression, whose value is the whole input of the called skill, or a map from the names of the members of that input to their values. A value in the map is JSON data, and every string in it, at any depth, is a whole value, a template or a literal as the [expression profile](../../profiles/expression-cel.md#embedding-in-manifests) defines. When `with` is left out, the input is `{}`.

**Scope.** The expressions of an element MAY use `input`, the input of the composite skill, and `steps.<id>.output` for the elements listed before it. The expression of `result` MAY use `input` and the output of every element.

**Connections of an element.** Every connection that the called skill needs is bound to a connection of the composite skill: to the one that `steps[].connections` maps its local name to, or, when the map does not name it, to the connection of the composite skill with the same local name.

### Prompt

One call of an AI model, whose answer is the structured output of the skill. The model is given a prompt made from a template, and is asked for a value of the output type of the skill; there is no loop and the model calls no skills. An [agent](agent.md) is for a model that uses tools.

```yaml
connections:
  classifier: model-provider
implementation:
  kind: prompt
  model:
    connection: classifier
    parameters:
      temperature: 0
  template:
    file: prompts/classify-sample.md
  variables:
    note: ${ input.note }
    mass: ${ input.grams } g
```

| Member | Required | Meaning |
| --- | --- | --- |
| `model` | yes | The [model](#models); `model.connection` is a local name of `connections`. |
| `template` | yes | The prompt: a non-empty string, or a [file reference](common.md#file-references) to a file of the package. |
| `variables` | no | A map from the name of a variable to its value. |

The output type of the call is the `output` of the skill; the implementation has no type of its own.

**The template.** A template is Markdown text, written inline or kept in a file that MUST be UTF-8 text. It is literal: it is not a manifest string, and `${` in it is ordinary text. It contains no logic, only placeholders:

- A **placeholder** is `{{`, optional spaces, the name of a variable, optional spaces and `}}`: `{{ note }}`, `{{note}}`. The name of a variable matches `^[a-z][a-zA-Z0-9]*$`.
- Any other text, `{{` and `}}` included when they do not form a placeholder, is copied into the prompt unchanged. There is no escape and nothing else is recognised: no conditions, loops, filters or partials.
- An engine MUST replace each placeholder by the text of the value of its variable, and MUST NOT change anything else.

**Variables.** Each variable is bound to a string that is a whole value, a template or a literal over the scope `input`, by the rules of the [expression profile](../../profiles/expression-cel.md#embedding-in-manifests); its type is the type of that value. The text that replaces a placeholder is the value itself when it is a string; a number or a boolean is converted to a string as the expression profile converts the value of an expression embedded in a template; any other value is written as JSON text in the canonical form of [RFC 8785](https://www.rfc-editor.org/rfc/rfc8785). A variable is a member of `variables`, so a plain path such as `${ input.note }` to an optional field may be [absent](../../profiles/expression-cel.md#plain-paths): the variable then has no value, and its placeholder is replaced by the empty text.

### Remote

A call to an external endpoint through an **adapter**: a piece of an engine that a package supplies and that knows how to call one kind of endpoint, such as a server of a tool protocol or an HTTP interface described by a document.

```yaml
connections:
  scheduler: lab-tools/tool-server
implementation:
  kind: remote
  adapter: lab-tools/tool-protocol
  endpoint:
    connection: scheduler
  configuration:
    operation: book-slot
```

| Member | Required | Meaning |
| --- | --- | --- |
| `adapter` | yes | The adapter, `<package>/<name>`: the package that declares it in its [`adapters`](package.md#adapters) and its name there. The specification defines no adapter of its own. |
| `endpoint` | yes | An absolute URI with a scheme, at most 2048 characters, or `{connection: <local name>}`, a connection of the skill that holds the address and the credentials. |
| `configuration` | no | The configuration of the adapter for this skill, such as which operation of the endpoint to call. |

The adapter is given the input of the skill and returns its output. `adapter` MUST name an adapter that a package available to the skill declares — the package of the skill or a package it depends on directly ([PGV092](../validation.md#pgv092)). `configuration` is open in the schema, because its schema is declared with the adapter, and it MUST be valid against that schema, `{}` when it is left out ([PGV093](../validation.md#pgv093)); it is literal data, in which `${` is not an expression, and it MUST NOT hold a secret: credentials come from a connection.

## Models

A prompt skill and an [agent](agent.md) name the model they call in the same form ([schema](../../schemas/common/model.schema.json)):

| Member | Required | Meaning |
| --- | --- | --- |
| `connection` | yes | The local name of a connection of the type [`model-provider`](connection.md#the-model-provider). |
| `parameters` | no | The parameters of every call. |

The parameters are a closed set, so that a misspelt name is rejected instead of being passed to a provider that ignores it:

| Parameter | Value | Meaning |
| --- | --- | --- |
| `temperature` | a number, at least 0 | How random the sampling is; 0 is the least random. |
| `topP` | a number greater than 0 and at most 1 | Sample only from the most probable tokens whose probabilities add up to this share. |
| `maxOutputTokens` | an integer, at least 1 | The largest number of tokens the model may produce in one call. |
| `stopSequences` | distinct non-empty strings | Texts at which the model stops; the text that stops it is not part of the output. |

A parameter that is left out takes the default of the provider. The bounds that a provider sets beyond these, such as the largest temperature, are not part of the specification. An engine MUST NOT drop a parameter silently: when the provider of the connection does not support a parameter or its value, the call MUST fail.

## Agents and processes as skills

Wherever a manifest calls a skill — an element of a composite skill, a skill an agent may use, a guardrail, a step of a process that calls a skill — the reference MAY resolve to a `Skill`, an `Agent` or a `Process`. Which one it resolves to is decided statically, by the [static rules](#static-rules) below, never at run time. An agent or a process called in this way behaves as a skill whose input type and output type are its own, whose connections are those it needs, and whose effects are derived from what it calls; the chapters of those kinds say how ([an agent as a skill](agent.md#an-agent-as-a-skill)).

## Static rules

The static rules of a skill — the rules beyond the schemas, checked before anything runs — are stated once, each with its code, severity, location, message and fix, in the catalogue of [static validation](../validation.md#the-catalogue). Every expression is checked in the variables that [`scope`](../validation.md#scope-introspection) gives at its place, with the codes of the [expression profile](../../profiles/expression-cel.md#codes). The rules that concern a skill are:

- [PGV050](../validation.md#pgv050) — Effect is not declared.
- [PGV051](../validation.md#pgv051) — Prompt skill does not declare model.invoke.
- [PGV052](../validation.md#pgv052) — Composite skill does not declare the effects of its elements.
- [PGV037](../validation.md#pgv037) — Connection type is not declared.
- [PGV043](../validation.md#pgv043) — Local connection name is not a connection of the skill.
- [PGV044](../validation.md#pgv044) — Model connection is not of the type model-provider.
- [PGV045](../validation.md#pgv045) — Element binds a connection the called skill does not need.
- [PGV046](../validation.md#pgv046) — Connection of the called skill is not bound.
- [PGV087](../validation.md#pgv087) — Element identifier is not unique.
- [PGV015](../validation.md#pgv015) — Reference or name resolves to no manifest.
- [PGV016](../validation.md#pgv016) — Reference names a manifest of another kind.
- [PGV017](../validation.md#pgv017) — Reference is ambiguous.
- [PGV036](../validation.md#pgv036) — Skill or agent calls itself.
- [PGV025](../validation.md#pgv025) — Expression reads a step not certain to have completed.
- [PGV027](../validation.md#pgv027) — Step identifier is a keyword of the expression language.
- [PGV021](../validation.md#pgv021) — Value is not assignable to the type that receives it.
- [PGV088](../validation.md#pgv088) — Placeholder names no variable.
- [PGV089](../validation.md#pgv089) — Variable is named by no placeholder (warning).
- [PGV020](../validation.md#pgv020) — Referenced file is not UTF-8 text.
- [PGV090](../validation.md#pgv090) — Function does not have the form of its runtime.
- [PGV119](../validation.md#pgv119) — Code implementation has not exactly one of source and artifact.
- [PGV120](../validation.md#pgv120) — Module of the artifact does not suit the runtime.
- [PGV018](../validation.md#pgv018) — File reference leads outside the package.
- [PGV019](../validation.md#pgv019) — Referenced file does not exist.
- [PGV091](../validation.md#pgv091) — Runtime is not supported by the engine.
- [PGV092](../validation.md#pgv092) — Adapter is not declared by an available package.
- [PGV093](../validation.md#pgv093) — Configuration is not valid for its adapter.
