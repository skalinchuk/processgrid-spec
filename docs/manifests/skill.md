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
    entrypoint: lab_skills.weighing:weigh_sample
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

A function written in the language of an engine and shipped in the code of the package.

| Member | Required | Meaning |
| --- | --- | --- |
| `runtime` | yes | `python`, `typescript`, `dotnet` or `java`. |
| `entrypoint` | yes | The function, `<module>:<symbol>`: no whitespace, one `:`, at most 512 characters. |

What the two parts of `entrypoint` are depends on the runtime:

| Runtime | `<module>` | `<symbol>` | Example |
| --- | --- | --- | --- |
| `python` | a dotted module path | a function, or a dotted path to one inside the module | `lab_skills.weighing:weigh_sample` |
| `typescript` | a path of a JavaScript or TypeScript module, relative to the root of the package | a named export | `src/cold-room.js:readTemperature` |
| `dotnet` | the full name of a type | a static method of the type | `Lab.Skills.Weighing:WeighSample` |
| `java` | the binary name of a class | a static method of the class | `example.lab.skills.Weighing:weighSample` |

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

**Variables.** Each variable is bound to a string that is a whole value, a template or a literal over the scope `input`, by the rules of the [expression profile](../../profiles/expression-cel.md#embedding-in-manifests); its type is the type of that value. The text that replaces a placeholder is the value itself when it is a string; a number or a boolean is converted to a string as the expression profile converts the value of an expression embedded in a template; any other value is written as JSON text in the canonical form of [RFC 8785](https://www.rfc-editor.org/rfc/rfc8785).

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
| `adapter` | yes | The adapter, `<package>/<name>`: the package that supplies it and its name there. The specification defines no adapter of its own. |
| `endpoint` | yes | An absolute URI with a scheme, at most 2048 characters, or `{connection: <local name>}`, a connection of the skill that holds the address and the credentials. |
| `configuration` | no | The configuration of the adapter for this skill, such as which operation of the endpoint to call. |

The adapter is given the input of the skill and returns its output. `configuration` is open in the schema, because its schema is declared with the adapter; it is literal data, in which `${` is not an expression, and it MUST NOT hold a secret: credentials come from a connection.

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

These rules are beyond what the schema checks. They are checked before anything runs, and a violation is a diagnostic of the area `V`; the codes are assigned by the chapter on static validation.

- Every effect in `effects` MUST be a core effect or an effect declared by a package available to the skill ([Effects](common.md#effects)).
- A skill whose implementation is `prompt` MUST declare the effect `model.invoke`.
- A composite skill MUST declare every effect that any of its elements declares or, for an agent or a process, has.
- Every connection type in `connections` MUST be the built-in type `model-provider` or a type declared by a package available to the skill.
- The `model.connection` of a prompt implementation MUST be a key of `connections`, and its connection type MUST be `model-provider`.
- The connection of an `endpoint` of a remote implementation MUST be a key of `connections`.
- In an element of a composite skill, every key of `connections` MUST be a local name of a connection the called skill needs, and every value MUST be a key of the `connections` of the composite skill.
- Every connection that the called skill of an element needs MUST be bound, as [Composite](#composite) says, to a connection of the composite skill of the same connection type.
- The `id` of every element of a composite skill MUST be unique in the chain.
- Every `uses` of an element MUST resolve, as a [reference](common.md#references-to-manifests), to exactly one manifest that is a `Skill`, an `Agent` or a `Process`. When manifests of more than one of these kinds have the name and a version that satisfies the range, the reference is ambiguous and is an error.
- A composite skill MUST NOT call itself, directly or through the skills, agents and processes it calls.
- The expressions of an element MUST use only `input` and the outputs of the elements listed before it; the expression of `result` only `input` and the outputs of the elements.
- The input that `with` makes, `{}` when it is left out, MUST be assignable to the input type of the called skill, and the type of `result` MUST be assignable to the output type of the composite skill, by the [assignability](../../profiles/json-schema-profile.md#assignability) of the type profile.
- The expressions of the variables of a prompt implementation MUST use only the scope `input`.
- Every placeholder of a prompt template MUST name a variable of `variables`. A variable that no placeholder names is a warning.
- A template given as a file reference MUST refer to a file that is UTF-8 text, by the rules of [File references](common.md#file-references).
- The `entrypoint` of a code implementation MUST have the form its runtime requires ([Code](#code)) and MUST name a function in the code of the package. An engine that does not support the `runtime` of a skill MUST report the skill as one it cannot run, and MUST NOT accept it.
- The `adapter` of a remote implementation MUST be supplied by a package available to the skill, and `configuration`, `{}` when it is left out, MUST be valid against the schema of the configuration of that adapter.
