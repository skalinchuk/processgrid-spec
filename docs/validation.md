# Static validation

Static validation decides, before anything runs, whether a set of manifests is correct beyond the shape their schemas check: whether every reference resolves, whether every value fits the type that receives it, whether every expression is well-typed in the scope it is written in, whether every graph can be traversed and can end, whether connections, secrets and effects are available where the manifests run, and whether versions and lockfiles agree with their content. This chapter is the one catalogue of these rules. Each rule has a diagnostic code of the area `V`, a severity, the location it is reported at, a template of its message and a template of its suggested fix.

The chapter is normative. The key words MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT, SHOULD, SHOULD NOT, RECOMMENDED, NOT RECOMMENDED, MAY and OPTIONAL are to be interpreted as described in BCP 14 ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) when, and only when, they appear in all capitals. The chapters on [manifests](manifests/) define what manifests mean and link to the rules of this catalogue; each static rule is stated here once. How diagnostics are written and used is explained in [Diagnostics](diagnostics.md); their format is defined in [the conventions](conventions.md#diagnostics).

The examples come from the laboratory of the other chapters.

## Contents

- [What is checked, and against what](#what-is-checked-and-against-what)
- [How the rules are applied](#how-the-rules-are-applied)
- [The type of a value](#the-type-of-a-value)
- [Scope introspection](#scope-introspection)
- [The catalogue](#the-catalogue)
  - [Reading and schema validity](#reading-and-schema-validity)
  - [Identity and reference resolution](#identity-and-reference-resolution)
  - [Type-check of every edge](#type-check-of-every-edge)
  - [Expressions and scope](#expressions-and-scope)
  - [Reachability](#reachability)
  - [Termination](#termination)
  - [Connections and secrets](#connections-and-secrets)
  - [Effects](#effects)
  - [Versions, packages and the lockfile](#versions-packages-and-the-lockfile)
  - [Further rules of processes](#further-rules-of-processes)
  - [Further rules of skills and agents](#further-rules-of-skills-and-agents)
  - [Further rules of triggers and environments](#further-rules-of-triggers-and-environments)
  - [Further rules of suites and policies](#further-rules-of-suites-and-policies)
- [Rules by kind](#rules-by-kind)

## What is checked, and against what

Static validation is a function of its inputs, like the [interpreter](../semantics/interpreter.md#the-contract): it reads no clock except where a rule says so, and nothing from the network. Its inputs are:

| Context | What it is | Rules that need it |
| --- | --- | --- |
| **M**, the manifests | The manifests checked together: those submitted, a [package](manifests/package.md) with the packages it depends on, or the manifests of a [conformance case](../conformance/README.md#validation). A reference resolves among them or not at all. | Every rule. |
| **P**, the files of a package | The files of the packages, other than manifests: schema files, prompts, datasets, the lockfile. | Rules about file references, types in files, datasets and lockfiles. |
| **E**, an environment | The `Environment` a manifest is checked for, with its secret store and the policy that applies to it. | Rules about bindings, secrets, effects permitted and channels. They are checked when the manifests are checked for that environment, such as when a channel is moved. |
| **R**, a registry | The versions applied to an engine and their states ([Immutability](versioning.md#immutability)). | Rules about versions in a registry. They are checked when a version is applied or changes its state. |
| **N**, the engine | What the engine itself supports: runtimes, providers, adapters, currencies. | Rules that depend on the engine. Their outcome may differ from engine to engine, which the rule then says. |

Each rule of the catalogue names, in the column **Needs**, the contexts it needs beyond **M**. A rule whose context is not given is not checked: a set of manifests checked without an environment is not reported for secrets that a store lacks.

- An engine MUST check every rule of this catalogue whose contexts it is given, and MUST report every violation it finds as a [diagnostic](conventions.md#diagnostics) with the code, the severity and the location the rule gives.
- A set of manifests passes static validation when checking it produces no diagnostic of severity `error`. A `warning` does not fail it; the [static gate](manifests/policy.md#the-gates) of a policy can be told to fail on warnings.
- Several rules can be violated at once; each violation is its own diagnostic. Two violations of one rule at different locations are two diagnostics.

## How the rules are applied

So that every engine reports the same diagnostics for the same manifests, a rule is checked only on what the rules it depends on have accepted. An engine MUST NOT report a diagnostic of a rule for a part of the manifests that the rule cannot be applied to for one of the reasons below, and MUST report the diagnostic of the reason instead.

1. A file that cannot be read as one manifest ([PGV001](#pgv001)–[PGV003](#pgv003)) takes part in no other rule.
2. A manifest that is not valid under the schema of its kind (the `PGS` codes) takes part in no other rule, and a reference to it is neither resolved nor reported. An engine MAY check the other manifests of the set.
3. A type that is not a profile schema ([PGV004](#pgv004)–[PGV011](#pgv011), or `PGS` codes of `type-reference.schema.json`) is not used: no edge that it is a side of is checked, and no expression that reads a value of it is type-checked beyond that read.
4. A reference that does not resolve ([PGV015](#pgv015)–[PGV017](#pgv017)) contributes no type, no effect and no connection: the rules that would need what it names are not checked for it.
5. A step that is not reachable ([PGV032](#pgv032)) has no scope: its expressions are not checked.
6. An expression with a syntax error or a type error (`PGX` codes) has no type: the rule of its position ([PGV021](#pgv021), [PGV023](#pgv023)) is not checked for it.

The order in which an engine applies the rules is otherwise free: the outcome is the set of diagnostics, never their order.

## The type of a value

Many positions hold a **value** that is JSON data in which strings may be [expressions](manifests/common.md#expressions-templates-and-plain-paths): the `with` of a step, the `output` of an `end`, `initialState`, the `input` of a trigger. A position that receives such a value has a type, and the [edge rule](#type-check-of-every-edge) compares the type of the value with it by [assignability](../profiles/assignability.md). The **type of a value** is a schema of the type profile, computed from the value without evaluating it:

| The value is | Its type |
| --- | --- |
| an object | A closed record, `additionalProperties: false`, with one property for each member, whose schema is the type of the member's value. Every member is required, except a member whose value is a whole value that may be absent (below). |
| an array | `{"type": "array", "prefixItems": [...], "items": false, "minItems": n}`, with the type of each element in `prefixItems` and *n* the number of elements; the empty array is `{"type": "array", "maxItems": 0}`. |
| a whole value that is a [plain path](../profiles/expression-cel.md#plain-paths) | The schema of the location the path addresses, as the scope gives it, unchanged. |
| any other whole value | The [schema of the expression](../profiles/expression-cel.md#the-schema-of-an-expression): a list produced by `filter` keeps the schema of its items, a list produced by `map` the `minItems` and `maxItems` of the list it goes through, a count is `{"type": "integer", "minimum": 0}`, and a computed arithmetic result and every other computed value carry no bounds. |
| a template | `{"type": "string"}`. |
| a literal string, a number, a boolean, `null` | `{"const": v}`, with *v* the value. |

A whole value that is a plain path to an optional field, written as the value of a member of an object, **may be absent**: when the field is absent, the member is left out ([Plain paths](../profiles/expression-cel.md#plain-paths)). Its member is then not required in the record.

A position that is left out has the value its chapter gives it, such as `{}` for a `with` that is not written, and that value has its type as above.

The type of a value keeps the bounds that the schemas of the scopes declare wherever the value is read from them, and gives no bounds to what an expression computes. A worked example: a process whose input type is

```yaml
type: object
properties:
  vialIds: {type: array, items: {type: string, maxLength: 12}}
  grams: {type: number, minimum: 0, maximum: 500}
required: [vialIds, grams]
additionalProperties: false
```

ends with

```yaml
output:
  vials: ${ input.vialIds.filter(v, v.startsWith('V-')) }
  count: ${ size(input.vialIds) }
  grams: ${ input.grams }
  doubled: ${ input.grams * 2.0 }
```

The type of this `output` is a closed record with the four required members `vials` of `{"type": "array", "items": {"type": "string", "maxLength": 12}}`, `count` of `{"type": "integer", "minimum": 0}`, `grams` of `{"type": "number", "minimum": 0, "maximum": 500}` and `doubled` of `{"type": "number"}`. It is assignable to an output type that declares `vials` with items of at most 12 or of at most 20 characters, `count` with `minimum: 0` and `grams` between 0 and 500 or between 0 and 1000; [PGV021](#pgv021) reports it at the `output` when the output type requires items of at most 8 characters, a `count` of at least 1, `grams` of at most 100, or any bound at all on `doubled`.

## Scope introspection

Which variables an expression can read, and their types, is the function

```text
scope(manifests, process, stepId) → {variable: type}
```

from the manifests checked together, a process among them, and the identifier of one of its steps, to a map from the name of each variable that exists in the expressions of that step to its type, a schema of the type profile. The function is part of the definition of static validation: every expression of the step MUST be well-typed, by the [expression profile](../profiles/expression-cel.md#typing-rules), with these variables and no others, and a tool that tells an author what can be written at a step MUST answer with this function. It is defined for every step that is reachable from the start of its graph ([PGV032](#pgv032)); its value depends only on the manifests.

### The variables

| Variable | Exists | Type |
| --- | --- | --- |
| `input` | always | The input type of the process. |
| `state` | when the process has a `state` | The state type of the process. |
| `steps` | always | A closed record with one required property for each step *d* in the facts *F*(`stepId`) below. Its schema is `{"type": "object", "properties": {"output": O}, "required": ["output"], "additionalProperties": false}` when *F* holds `output` for *d*, with *O* the [output type of *d*](#the-output-type-of-a-step), and `{"type": "object", "properties": {"error": X}, "required": ["error"], "additionalProperties": false}` when *F* holds `error`, with *X* the schema of a typed error, [`error`](../schemas/common/run.schema.json) of the shared values of runs. |
| the name in `as` of each enclosing `map` | inside the body of a `map` step, and of every `map` that encloses that body | The schema of the items of the list type of the map's `items` expression ([the type of a value](#the-type-of-a-value)). |

`trigger` never exists in a process ([Input and the scope `trigger`](manifests/trigger.md#input-and-the-scope-trigger)).

### The facts at a step

The facts *F*(*s*) at a step *s* say which steps are certain to have ended, and how, every time the run reaches *s*: a map from step identifiers to `output` or `error`. They are computed for each graph — the process's graph, the `body` of a `map`, each branch of a `parallel` — over its **edges**:

- a **completion edge** from a step *u* to the step it routes to when it completes: its `next`; for a `branch`, the `next` of every case and its `default`;
- a **failure edge** from *u* to its `onError`, when `onError` is a step identifier.

The **contribution** of an edge from *u* is *F*(*u*) with the entry for *u* replaced: by `output` along a completion edge when *u* is of a kind that completes with an output (`skill`, `agent`, `map`, `parallel`, `subprocess`, `wait`, `human`); removed along a completion edge of a `branch` or `set`; by `error` along a failure edge.

Then, for every step *v* of the graph, *F*(*v*) holds an entry *d* ↦ *k* exactly when every contribution that reaches *v* holds *d* ↦ *k*. The contributions that reach *v* are those of the edges into *v* and, when *v* is the `start` of the graph, the **initial facts** of the graph: the empty map for the graph of the process, and *F*(*h*) for a sub-graph of a step *h*. *F* is the greatest solution of these equations: the one computed by starting every *F*(*v*) but the initial facts at the map of every step to every outcome and repeating the equations until nothing changes. A step of the graph that has no incoming contribution is not reachable, and has no facts.

So a step reads `steps.<d>.output` where, on every path from the start of the process to it, the last visit of *d* left *d* by a completion edge, and `steps.<d>.error` where on every such path it left *d* by its failure edge. A step of a sub-graph reads what its holder reads, and the steps of its own graph; a step after the holder reads the holder's output, never the steps inside it.

### The output type of a step

| Kind | Output type |
| --- | --- |
| `skill`, `agent` | The output type of the manifest its `uses` resolves to. |
| `subprocess` | With `mode: sync`, the output type of the process its `uses` resolves to; with `detached`, `{"type": "object", "properties": {"runId": R}, "required": ["runId"], "additionalProperties": false}`, with *R* the schema [`runId`](../schemas/common/run.schema.json) of the shared values of runs. |
| `map` | `{"type": "array", "items": B}`, with *B* the result type of its `body`. |
| `parallel` | With `join: all`, a closed record with one required property for each branch, named after it, whose schema is the result type of the branch. With `join: first`, `anyOf` of one closed record for each branch, with the required properties `branch`, `{"const": <name>}`, and `output`, the result type of the branch. |
| `wait` | For `until.type: signal`, the payload type of the signal, or the unconstrained type `{}` when it declares none, because the step then completes with whatever the signal carries, of any JSON type, or with `{}` for a signal without a payload ([I-WAIT-4](../semantics/steps/wait.md#a-signal)); otherwise `{"type": "object", "additionalProperties": false}`, the type of the empty object it completes with. |
| `human` | The form type. |

The output of a wait on a signal without a payload type therefore cannot be used in an expression: its schema `{}` has no type in the [expression profile](../profiles/expression-cel.md#from-json-schema-to-profile-types), so reading `steps.<id>.output` is `PGX217`, even where the position that would receive the value admits every value. Such a wait only waits for the signal. Declaring the `payload` type of the signal gives the output that type, so that expressions can read it, and the wait then consumes only signals whose payload has it.

The **result type** of a sub-graph is the type of the `output` of its `end` steps: the type of the one value when they all have values of the same type, compared as JSON data, and otherwise `anyOf` of the distinct types, in the order of the step identifiers by code point. When that union is not a profile schema, the result type is `{}`, and [PGV024](#pgv024) warns about it.

### Other positions

The same function, with these differences, gives the variables of the other places that hold expressions:

| Place | Variables |
| --- | --- |
| `initialState` of a process | `input` only. |
| A failure in the `onError` of a step *s* | `scope(manifests, process, s)`, and in `steps` an entry for *s* with `error`. |
| An element of a composite skill | `input`, the input type of the skill, and `steps` with an entry `output` for every element listed before it, of the output type of the skill it calls. |
| The `result` of a composite skill | `input` and `steps` with an entry for every element. |
| A variable of a prompt implementation | `input` only. |
| An expression of a trigger | `trigger` only, of the context type of the trigger's type ([Input and the scope `trigger`](manifests/trigger.md#input-and-the-scope-trigger)). |

### A worked example

```yaml
apiVersion: processgrid/v1alpha1
kind: Process
metadata:
  name: batch-intake
  version: 1.0.0
spec:
  input:
    type: object
    properties:
      sampleIds: {type: array, items: {type: string, pattern: "^S-[0-9]{6}$"}}
    required: [sampleIds]
    additionalProperties: false
  output:
    type: object
    properties:
      accepted: {type: boolean}
      batchId: {type: string}
    required: [accepted, batchId]
    additionalProperties: false
  state:
    type: object
    properties:
      rechecks: {type: integer, minimum: 0}
    required: [rechecks]
    additionalProperties: false
  initialState:
    rechecks: 0
  errors:
    intake-failed:
      description: The batch could not be registered.
  start: register
  steps:
    register:
      kind: skill
      uses: register-batch@^1.0
      with:
        sampleIds: ${ input.sampleIds }
      next: weighAll
      onError: reportFault
    weighAll:
      kind: map
      items: ${ input.sampleIds }
      as: sampleId
      concurrency: 4
      body:
        start: weigh
        steps:
          weigh:
            kind: skill
            uses: weigh-sample@^1.2
            with:
              sampleId: ${ sampleId }
            next: weighed
          weighed:
            kind: end
            output: ${ steps.weigh.output }
      next: review
    review:
      kind: branch
      cases:
        - when: ${ steps.weighAll.output.all(w, w.grams > 0.5) }
          next: accept
      default: recheck
    recheck:
      kind: human
      title: Recheck batch ${ steps.register.output.batchId }
      form: {type: object, properties: {confirmed: {type: boolean}}, required: [confirmed], additionalProperties: false}
      assignees: [group:lab-technicians]
      next: accept
    accept:
      kind: end
      output:
        accepted: true
        batchId: ${ steps.register.output.batchId }
    reportFault:
      kind: end
      fail:
        error: intake-failed
        message: Registration failed with ${ steps.register.error.type }.
```

Let `register-batch` have the output type `{batchId: string}`, required and closed, written *Reg* below, and `weigh-sample` the output type *Weighed*. The facts and the scope of each step are:

| Step | *F*(step) | `scope(…, batch-intake, step)` |
| --- | --- | --- |
| `register` | — | `input`, `state`, `steps: {}` |
| `weighAll` | `register` ↦ `output` | `input`, `state`, `steps: {register: {output: Reg}}` |
| `weigh` (body) | `register` ↦ `output`, the initial facts of the body | `input`, `state`, `sampleId: {type: string, pattern: "^S-[0-9]{6}$"}`, `steps: {register: {output: Reg}}` |
| `weighed` (body) | `register` ↦ `output`, `weigh` ↦ `output` | as for `weigh`, and `steps.weigh: {output: Weighed}` |
| `review` | `register`, `weighAll` ↦ `output` | `input`, `state`, `steps: {register: {output: Reg}, weighAll: {output: {type: array, items: Weighed}}}` |
| `recheck` | as for `review`: the edge from `review` is a completion edge of a `branch` | as for `review` |
| `accept` | `register`, `weighAll` ↦ `output`; `recheck` only on one of the two edges into it, so not certain | as for `review` |
| `reportFault` | `register` ↦ `error` | `input`, `state`, `steps: {register: {error: X}}` |

The result type of the body is *Weighed*, the schema of the plain path `steps.weigh.output`. In `accept`, `steps.recheck.output.confirmed` would be [PGV025](#pgv025): `recheck` is not certain to have completed. In `reportFault`, `steps.register.output` would be [PGV025](#pgv025) and `steps.register.error.type` is well-typed. In `weighAll`, an expression that read `sampleId` would be `PGX201`: the item variable exists only inside the body.

## The catalogue

Each table lists the rules of one group. **Needs** names the contexts beyond **M** that the rule reads ([What is checked](#what-is-checked-and-against-what)). **At** is the location of the diagnostic: a JSON pointer, written relative to the manifest whose rule is broken, and the `source` is that manifest. **Message** and **Fix** are templates: a name in braces is filled in with the value it names, and the wording is [not stable](conventions.md#stability-of-codes-and-messages). A fix template written with "replacement" says that the diagnostic carries a [replacement](conventions.md#suggested-fixes) as well as a description. The severity is part of the definition of the code. No code of this area fixes the shape of `expected` and `actual` yet.

The machine-readable list of every code, with its title and severity, is [`schemas/common/diagnostic-codes.json`](../schemas/common/diagnostic-codes.json).

### Reading and schema validity

A manifest MUST be read as [Reading a manifest](manifests/common.md#reading-a-manifest) describes, and MUST be valid under the schema of its kind. A violation of the schema is reported with the codes of the area `S`, at the locations that [Diagnostics of a schema violation](diagnostics.md#diagnostics-of-a-schema-violation) fixes; the codes are listed in [`schema-diagnostics.json`](../schemas/common/schema-diagnostics.json). The value of every [type position](manifests/common.md#types) MUST in addition satisfy the rules of the [type profile](../profiles/json-schema-profile.md#the-rules-the-meta-schema-cannot-express) that its meta-schema cannot express, below.

| Code | Severity | Needs | Rule | At | Message | Fix |
| --- | --- | --- | --- | --- | --- | --- |
| <a id="pgv001"></a>`PGV001` | error | P | A file of manifests holds exactly one YAML document that can be parsed. | `""` | The file is not one YAML document: {reason}. | Write exactly one YAML document in the file; when the error is on a line that holds `${`, quote the expression ([Quoting an expression](diagnostics.md#quoting-an-expression)). |
| <a id="pgv002"></a>`PGV002` | error | — | A mapping has no duplicate key. | the mapping | The key '{key}' appears more than once. | Remove one of the members named '{key}'. |
| <a id="pgv003"></a>`PGV003` | error | — | The data is JSON data: every key is a string; no tag outside the core schema; no `.inf`, `-.inf` or `.nan`; no alias that makes the data recursive; a scalar with a tag of the core schema has the form of that type. | the value | The value is not JSON data: {reason}. | Write the value as JSON data: {suggestion}. |
| <a id="pgv004"></a>`PGV004` | error | — | Every `pattern` of a type, a `propertyNames` pattern included, parses under the grammar of the [portable subset](../profiles/json-schema-profile.md#portable-regular-expressions). | the pattern, with `span` at the first offending construct | The pattern is not in the portable subset of regular expressions: {reason}. | Rewrite '{construct}' with the constructs of the portable subset. |
| <a id="pgv005"></a>`PGV005` | error | — | Every union of a type has branches of [disjoint types](../profiles/json-schema-profile.md#unions), and its object branches are discriminated by a required property fixed to distinct `const` values. | the `anyOf` or `oneOf` | The union is not discriminated: {reason}. | Give every object branch a required property such as 'kind' fixed to a distinct constant. |
| <a id="pgv006"></a>`PGV006` | error | P | Every `$ref` of a type resolves: a definition of the same root, or a schema file inside the package that exists, is a JSON document and a profile schema, and has the definition named. | the `$ref` | The reference '{ref}' does not resolve: {reason}. | Name a definition that exists: {candidates}. |
| <a id="pgv007"></a>`PGV007` | error | P | Every cycle of references [passes through](../profiles/json-schema-profile.md#references) `properties`, `items`, `prefixItems` or the values of a map. | the `$ref` that closes the cycle | The reference '{ref}' makes a recursion that is not guarded. | Make the recursive definition an object or an array that holds the reference. |
| <a id="pgv008"></a>`PGV008` | error | — | Every name in `required` is declared in `properties`. | the item of `required` | '{name}' is required but not declared in properties. | Declare '{name}' in properties, or remove it from required. |
| <a id="pgv009"></a>`PGV009` | error | — | Every `const` and `enum` value has a declared type of the schema (`null` only with a nullable type, a non-integer number only with `number`), and a `const` beside an `enum` is one of its values. | the value | The value {value} is not of the declared type {type}. | Write a value of type {type}, or change the type. |
| <a id="pgv010"></a>`PGV010` | error | — | The bounds of a schema admit at least one value: of numbers, of lengths, of the number of items. | the schema | The bounds admit no value: {reason}. | Widen the bounds so that at least one value satisfies them. |
| <a id="pgv011"></a>`PGV011` | error | — | `items: false` appears only beside `prefixItems`. | the `items` | 'items: false' without 'prefixItems' admits only the empty array. | Write 'maxItems: 0', or add 'prefixItems'. |

### Identity and reference resolution

What a reference is and among which manifests it resolves are defined by [References to manifests](manifests/common.md#references-to-manifests) and [Exports and resolution of references](manifests/package.md#exports-and-resolution-of-references). A **name** that a position requires to be the name of a manifest of a kind, without a range — the `process` of a trigger's target, the `connection` of a binding, the keys of the channels of an environment, the `environments` of a policy, the `suites` of a gate, the `suite` of a drift gate, the `suites` of the [canary analysis](manifests/policy.md#canary-analysis) of a policy, each of which names an `EvalSuite` — resolves to the manifest of that kind and name; a versioned manifest named without a range resolves through a channel where the position says so.

| Code | Severity | Needs | Rule | At | Message | Fix |
| --- | --- | --- | --- | --- | --- | --- |
| <a id="pgv012"></a>`PGV012` | error | — | No two manifests of the same kind have the same name and, for a versioned kind, the same version. | `/metadata` of each of the manifests | Another {kind} named '{name}'{version} is in {other}. | Rename one of them, or give it another version. |
| <a id="pgv013"></a>`PGV013` | error | — | The name in a reference is at most 63 characters long. | the reference, with `span` at the name | The name '{name}' is longer than 63 characters. | Use a name of at most 63 characters. |
| <a id="pgv014"></a>`PGV014` | error | — | A version range admits at least one version. | the range or reference, with `span` at the range | The range '{range}' admits no version. | Write a range whose lower bound is below its upper bound. |
| <a id="pgv015"></a>`PGV015` | error | — | Every reference and every name of a manifest resolves: a manifest of the kind the position requires, with that name and, for a reference, a version that satisfies the range, is visible to the manifest that refers to it. | the reference or name | No {kind} named '{name}'{range} is available{versions}. | Refer to an available {kind}: {candidates}; replacement when one name is closest. |
| <a id="pgv016"></a>`PGV016` | error | — | A reference or name does not name a manifest of another kind only: where no manifest of a required kind has the name, but one of another kind has. | the reference or name | '{name}' is a {found}, but a {kind} is required here. | Use a step or member that takes a {found}, or refer to a {kind}. |
| <a id="pgv017"></a>`PGV017` | error | — | A reference resolves to exactly one manifest: not to manifests of several of the kinds a position allows, such as a `Skill` and an `Agent` of one name, and not to manifests of one kind and name visible from several packages. | the reference | The reference '{reference}' is ambiguous: {candidates}. | Rename one of the manifests, or depend on only one of the packages. |
| <a id="pgv018"></a>`PGV018` | error | P | The resolved path of a [file reference](manifests/common.md#file-references) lies inside the package, through no `..` segment and no symbolic link that leaves it. | the `file` | The path '{path}' leads outside the package. | Move the file into the package and refer to it there. |
| <a id="pgv019"></a>`PGV019` | error | P | The file of a file reference exists and is a regular file. | the `file` | The file '{path}' does not exist{reason}. | Refer to a file that exists: {candidates}. |
| <a id="pgv020"></a>`PGV020` | error | P | A file that a member requires to be text — instructions, a prompt template — is UTF-8 text. | the `file` | The file '{path}' is not UTF-8 text. | Save the file as UTF-8. |

### Type-check of every edge

An **edge** is a place where a value produced by one part of the manifests is received by a position that has a type: the producer's output, or the [type of the value](#the-type-of-a-value) written at the position, is the source, and the consumer's input type is the target. Every edge MUST be assignable by the [assignability algorithm](../profiles/assignability.md) of the type profile; "not assignable" includes every case in which that algorithm answers so, the conservative ones too. The edges are:

| Source | Target | At |
| --- | --- | --- |
| the `with` of a `skill`, `agent` or `subprocess` step | the input type of the manifest its `uses` resolves to | the `with`, or the step when it has none |
| the `output` of an `end` step of the process's graph | the output type of the process | the `output` |
| a value of `assign` in a `set` step | the schema of that field of the state type | the value |
| `initialState` | the state type | `/spec/initialState` |
| the `answer` of an `onTimeout` with `action: complete` | the form type of the `human` step | the `answer` |
| the `payload` of a failure in an `end` or an `onError` | the payload type of its error type; a failure without `payload` is checked as the closed empty object, and a payload where the error type has no payload type is not assignable | the failure |
| the `input` of a trigger, or the `payload` of its context, or `{}` | the input type of the target process | the `input`, or `/spec` |
| the `with` of the `source` of a `condition` trigger | the input type of its skill | the `with` |
| the `with` of an element of a composite skill | the input type of the skill it calls | the `with` |
| the `result` of a composite skill | the output type of the skill | the `result` |
| the input type of an agent | the input type of each guardrail with `check: input` | the guardrail's `uses` |
| the output type of an agent | the input type of each guardrail with `check: output` | the guardrail's `uses` |
| the output type of a guardrail | the [verdict type](manifests/agent.md#guardrails) | the guardrail's `uses` |
| the [input of a metric for the target of the suite](manifests/eval-suite.md#the-metric-contract), an object of `case` and `observation` with the types of the target in their places | the input type of the metric's skill | the metric's `uses` |
| the output type of a metric's skill | `{"type": "object", "properties": {"score": {"type": "number", "minimum": 0, "maximum": 1}}, "required": ["score"], "additionalProperties": true}` | the metric's `uses` |

<a id="text-positions"></a>**Texts.** The `title` and the `instructions` of a `human` step, and the `message` of a typed failure, in the `fail` of an `end` step or in an `onError`, are texts for a human reader. No edge receives them. A text is a literal, a template, or one whole value, and a whole value may have a type other than `string`: it then has to have one of the types that an embedded expression of a template may have ([Embedding in manifests](../profiles/expression-cel.md#embedding-in-manifests)), and is written as a template writes it ([I-DECIDE-8](../semantics/interpreter.md#the-contract)). A list, an object, `null`, a nullable type, a timestamp and a duration are [PGV023](#pgv023), where the same expression within a template is `PGX216`. A text is the whole of its position and not the value of a member, so a plain path to a field that may be absent needs a presence test there (`PGX205`).

The edge into the input type of a metric's skill reads the types of the target as well: where the `target` of the suite does not resolve, or its input or output type is not used ([How the rules are applied](#how-the-rules-are-applied)), that edge is not checked.

A value of `assign` is the value of a member of an object, so a plain path there may be absent ([The type of a value](#the-type-of-a-value)). Its edge compares the schema of the field the path reads, whether or not the state type requires the assigned field: an absent value assigns nothing, and the state keeps what it had ([`set`](manifests/process.md#set)).

| Code | Severity | Needs | Rule | At | Message | Fix |
| --- | --- | --- | --- | --- | --- | --- |
| <a id="pgv021"></a>`PGV021` | error | — | The source of every edge is assignable to its target. | as the table of edges says | The value is not assignable to {target}: at {sourcePointer} of the value and {targetPointer} of the type, {reason}. | Change the value or the type so that {reason} no longer holds; replacement when the counterexample names a missing required member or a member the target does not declare. |
| <a id="pgv022"></a>`PGV022` | error | N | An engine that cannot complete an assignability decision within its resources reports this code and accepts nothing. It is a limit of the engine, not a verdict of the algorithm: an engine whose limit is reached where the algorithm answers "assignable" or "not assignable" does not conform on that edge. | as for `PGV021` | The engine could not decide whether the value is assignable to {target}. | Simplify the patterns of the two types. |
| <a id="pgv023"></a>`PGV023` | error | — | An expression has the type its position requires: the `items` of a `map` a list; the `when` of a case, a wait `condition`, a trigger's `filter` and the `condition` of a `condition` trigger `bool`; a wait `timestamp` that is an expression `timestamp`, or a `string` of the format `date-time`; an assignee that is an expression `string`; a [text](#text-positions) that is a whole value a type that a template can embed, `string`, `int`, `double`, `bool` or a string enumeration. | the string, with `span` at the expression | The expression has the type {actual}, but {expected} is required here. | Write an expression of type {expected}{suggestion}. |
| <a id="pgv024"></a>`PGV024` | warning | — | The `end` steps of a sub-graph give outputs whose types form a [union of the type profile](../profiles/json-schema-profile.md#unions). Otherwise the result type of the sub-graph is `{}`, and nothing that reads it is typed. | the step that holds the sub-graph | The end steps of {graph} give outputs of types that form no discriminated union; the result has no type. | Give every end step an output of the same type, or a discriminating member. |

### Expressions and scope

How expressions are used in each kind is explained in [Expressions in manifests](expressions.md). Every expression MUST be well-typed by the [expression profile](../profiles/expression-cel.md) in the variables that [`scope`](#scope-introspection) gives at its place, and is reported with the codes of the area `X` where it is not: a syntax error, a type error, a variable that does not exist (`PGX201`). Where the profile's rules and a rule below both apply to one mistake, the rule below is reported, because it names the cause.

| Code | Severity | Needs | Rule | At | Message | Fix |
| --- | --- | --- | --- | --- | --- | --- |
| <a id="pgv025"></a>`PGV025` | error | — | An expression reads `steps.<id>` only for a step or element *id* in its scope. Reported, instead of `PGX202`, when *id* is a step of the process or an element of the composite skill that is not certain to have completed there. | the string, with `span` at `steps.<id>` | The step '{id}' is not certain to have completed here: {reason}. | Read '{id}' only after every path to this step passes through it, or move the expression. |
| <a id="pgv026"></a>`PGV026` | error | — | An expression reads `steps.<id>.error` only where the scope holds the failure of *id*: where every path arrives through the `onError` of *id*. Reported, instead of `PGX202`, when *id* is in the scope with its output, or when the scope does not hold *id* and *id* has an `onError`. | the string, with `span` at `steps.<id>.error` | The failure of '{id}' is not known here; it is read only in the step its onError routes to. | Read the failure in '{handler}', the step the onError of '{id}' routes to. |
| <a id="pgv027"></a>`PGV027` | error | — | A step identifier, and the identifier of an element of a composite skill, is not `true`, `false`, `null` or `in`, the keywords of the expression profile. | the step | '{id}' is a keyword of the expression language and cannot be read as steps.{id}. | Rename the step, such as '{id}Step'. |
| <a id="pgv028"></a>`PGV028` | error | — | The name in `as` is an identifier of the expression profile — not a keyword and not a reserved word — is not `input`, `state`, `steps`, `trigger` or `math`, and is not the name in `as` of an enclosing `map`. | the `as` | '{name}' cannot name the item: {reason}. | Choose another name, such as '{suggestion}'; replacement. |

Two codes of the expression profile carry static rules of manifests: `PGX119` catches a hyphenated step name read as a subtraction, and `PGX201` a scope that is not visible at a place, such as `state` in a process without a state type or any scope but `trigger` in a trigger.

### Reachability

The graphs of a process — the graph of `spec`, the `body` of each `map`, each branch of each `parallel` — are defined in [Steps and their identifiers](manifests/process.md#steps-and-their-identifiers). Edges are as in [The facts at a step](#the-facts-at-a-step).

| Code | Severity | Needs | Rule | At | Message | Fix |
| --- | --- | --- | --- | --- | --- | --- |
| <a id="pgv029"></a>`PGV029` | error | — | The step identifiers of a process are unique across the whole process, sub-graphs included. | each step with the identifier | The step identifier '{id}' is used again at {other}. | Rename one of the steps. |
| <a id="pgv030"></a>`PGV030` | error | — | `start` and every `next`, `default`, case `next` and `onError` that is a step identifier name a step of the process. | the member | No step is named '{id}'. | Name an existing step: {candidates}; replacement when one identifier is closest. |
| <a id="pgv031"></a>`PGV031` | error | — | They name a step of the graph they are written in: a sub-graph is entered only through its `start` and left only through its `end` steps. | the member | '{id}' is a step of {graph}, not of the graph this step is in. | Route to a step of the same graph; leave a sub-graph through an end step. |
| <a id="pgv032"></a>`PGV032` | error | — | Every step of a graph is reachable from its `start` along its edges. | the step | The step '{id}' is never reached from '{start}'. | Route to '{id}' from a step of its graph, or remove it. |

### Termination

| Code | Severity | Needs | Rule | At | Message | Fix |
| --- | --- | --- | --- | --- | --- | --- |
| <a id="pgv033"></a>`PGV033` | error | — | From every step of a graph an `end` step of that graph is reachable along its edges: no loop is without a way out. | the step | No end step can be reached from '{id}'. | Give a step of the loop a case, a default or an onError that leads to an end step. |
| <a id="pgv034"></a>`PGV034` | error | — | Every cycle of a graph passes through a step that waits or does work outside the graph: a `skill`, `agent`, `subprocess`, `wait` or `human` step. A cycle of `branch`, `set`, `map` and `parallel` steps alone could spin within one reaction. | the step of the cycle whose identifier comes first by code point | The steps {cycle} form a loop in which nothing waits. | Put a step that waits or calls a skill into the loop, or end it. |
| <a id="pgv035"></a>`PGV035` | error | — | A process that calls itself through `subprocess` steps, directly or through other processes, can end the recursion: at least one process of the cycle of calls has a path from its `start` to an `end` step that passes through no `subprocess` step whose process is on the cycle. | the `uses` of the `subprocess` step that closes the cycle | The process '{name}' calls itself through {cycle} on every path. | Give one process of the cycle a path to an end step that does not call the next. |
| <a id="pgv036"></a>`PGV036` | error | — | A composite skill does not call itself, and an agent is not reachable from itself, through the skills, guardrails, agents and processes they call. | the reference that closes the cycle | '{name}' calls itself through {cycle}. | Remove the call that closes the cycle. |

### Connections and secrets

The rules of [Connection](manifests/connection.md), of the connections of a [skill](manifests/skill.md#connections) and of the bindings of an [environment](manifests/environment.md#connections).

| Code | Severity | Needs | Rule | At | Message | Fix |
| --- | --- | --- | --- | --- | --- | --- |
| <a id="pgv037"></a>`PGV037` | error | — | Every connection type — the `type` of a connection, a value of the `connections` of a skill — is the built-in type `model-provider` or a type declared by a package available to the manifest. | the type | The connection type '{type}' is not declared by an available package. | Depend on the package that declares '{type}', or use a declared type: {candidates}. |
| <a id="pgv038"></a>`PGV038` | error | — | The `configuration` of a connection, `{}` when it is left out, is valid against the configuration schema of its type. | the offending location inside the configuration, or `/spec` when it is left out | The configuration is not valid for '{type}': {reason}. | {schemaFix} |
| <a id="pgv039"></a>`PGV039` | error | — | Every key of the `secrets` of a connection is a secret its type declares. | the key | The type '{type}' declares no secret '{name}'. | Use a secret the type declares: {candidates}. |
| <a id="pgv040"></a>`PGV040` | error | — | Every secret the type declares with `required: true` is given. | `/spec/secrets`, or `/spec` without it | The secret '{name}' that '{type}' requires is not given. | Add '{name}' to secrets as a secret reference. |
| <a id="pgv041"></a>`PGV041` | error | E | Every secret reference of a manifest used in an environment, and of a connection it binds, names a secret that exists in its secret store, under the prefix; an environment without `secretStore` supplies none. | the `secret` | The secret '{name}' does not exist in the store '{store}'{prefix}. | Create the secret in the store, or correct its name. |
| <a id="pgv042"></a>`PGV042` | error | N | The `provider` of a `model-provider` connection is one the engine recognises. Engines differ in the providers they recognise. | `/spec/configuration/provider` | The provider '{provider}' is not known to this engine. | Use a provider the engine knows: {candidates}. |
| <a id="pgv043"></a>`PGV043` | error | — | Every local connection name that an implementation uses — the `model.connection` of a prompt, the `connection` of the `endpoint` of a remote implementation, a value of the `connections` of a composite element — is a key of the `connections` of its skill. | the member | '{name}' is not a connection of this skill. | Add '{name}' to connections, or use one of: {candidates}. |
| <a id="pgv044"></a>`PGV044` | error | — | A connection through which a model is called — the `model.connection` of a prompt implementation, the connection bound to the `model.connection` of an agent — is of the type `model-provider`. | the `model.connection` | The connection '{name}' is of the type '{type}', but a model is called through 'model-provider'. | Use a connection of the type model-provider. |
| <a id="pgv045"></a>`PGV045` | error | — | Every key of the `connections` of a composite element is a local name of a connection that the called skill needs. | the key | The skill '{skill}' needs no connection '{name}'. | Use a local name of '{skill}': {candidates}. |
| <a id="pgv046"></a>`PGV046` | error | — | Every connection the called skill of an element needs is bound, as [Composite](manifests/skill.md#composite) says, to a connection of the composite skill of the same connection type. | the element | The connection '{name}' of '{skill}' is bound to nothing of the type '{type}'. | Map '{name}' in the element's connections to a connection of the type '{type}'. |
| <a id="pgv047"></a>`PGV047` | error | E | Every local connection name that a manifest running in the environment uses, the `judge` of a suite included, is bound in its `connections`, to a connection of the type the manifest requires. The model connection of the skill of a model-judged metric is not used by the suite, which calls the model through its judge ([Judge](manifests/eval-suite.md#judge)). | `/spec/connections` of the environment, or the binding | The connection '{name}' that '{manifest}' needs is {reason}. | Bind '{name}' to a connection of the type '{type}'. |
| <a id="pgv048"></a>`PGV048` | error | — | The root of the configuration schema of a declared connection type is a closed record. | the `configuration` | The configuration of '{type}' is not a closed record. | Write the configuration as an object with 'additionalProperties: false'. |
| <a id="pgv049"></a>`PGV049` | error | — | The configuration schema of a declared connection type does not declare a member with the name of a secret of the type. | the property | '{name}' is a secret of the type and cannot be a member of its configuration. | Remove '{name}' from the configuration; it is given in secrets. |

### Effects

The rules of [Effects](manifests/common.md#effects), of the effects of a [skill](manifests/skill.md#effects) and of an [environment](manifests/environment.md#effects). A **read-only effect** is `network.read`, `filesystem.read`, `database.read` or `model.invoke`; every other effect, an effect of a package included, may change something outside the engine.

| Code | Severity | Needs | Rule | At | Message | Fix |
| --- | --- | --- | --- | --- | --- | --- |
| <a id="pgv050"></a>`PGV050` | error | — | Every effect named — in the `effects` of a skill, the `approvals` of an agent, the `allow` and `deny` of an environment — is a core effect or an effect declared by a package available to the manifest. | the effect | '{effect}' is neither a core effect nor declared by an available package. | Use a declared effect: {candidates}; replacement when one is closest. |
| <a id="pgv051"></a>`PGV051` | error | — | A skill whose implementation is `prompt` declares `model.invoke`. | `/spec/effects` | A prompt skill calls a model but does not declare 'model.invoke'. | Add 'model.invoke' to effects; replacement. |
| <a id="pgv052"></a>`PGV052` | error | — | A composite skill declares every effect that one of its elements declares or, for an agent or a process, has. | `/spec/effects` | The effects {effects} of the elements are not declared. | Add {effects} to effects; replacement. |
| <a id="pgv053"></a>`PGV053` | error | — | No effect is both in the `allow` and the `deny` of an environment. | the entry in `deny` | '{effect}' is both allowed and denied. | Remove '{effect}' from one of the lists. |
| <a id="pgv054"></a>`PGV054` | error | E | Every skill that a process or agent a channel of the environment points to can invoke, directly or through agents, composite skills and processes, declares only effects that the environment permits. | the channel pointer in the environment | '{skill}', reachable from '{target}', has the effect '{effect}', which the environment does not permit. | Allow '{effect}' in the environment, or point the channel to a version that does not need it. |
| <a id="pgv055"></a>`PGV055` | warning | — | Every effect in the `approvals` of an agent is an effect of one of its skills or guardrails. | the effect | No skill of the agent has the effect '{effect}'; the approval never applies. | Remove '{effect}' from approvals, or check the list of skills. |
| <a id="pgv056"></a>`PGV056` | error | — | A skill that may not change anything outside the engine — the `source` of a `condition` trigger, the skill of a model-judged metric — declares only read-only effects. | the reference to the skill | '{skill}' has the effect '{effect}', which may change something outside the engine. | Use a skill whose effects are read-only. |
| <a id="pgv057"></a>`PGV057` | error | — | The skill of a deterministic metric declares no effect. | the metric's `uses` | The metric skill '{skill}' is deterministic but has the effects {effects}. | Use a skill that only computes, or make the metric model-judged. |

### Versions, packages and the lockfile

The rules of [Versions of manifests](versioning.md) and [Package](manifests/package.md).

| Code | Severity | Needs | Rule | At | Message | Fix |
| --- | --- | --- | --- | --- | --- | --- |
| <a id="pgv058"></a>`PGV058` | error | — | Every number of a manifest survives the round trip of canonical JSON ([Canonical JSON](versioning.md#canonical-json)). | the number | The number {number} cannot be written exactly in canonical JSON. | Write the number so that it is an IEEE 754 double exactly, or as an integer of minor units. |
| <a id="pgv059"></a>`PGV059` | error | R | A manifest applied under the kind, name and version of a version in the registry has that version's digest. | `/metadata/version` | {kind} '{name}' {version} is already applied with the digest {digest}; this one has {other}. | Give the changed manifest a new version. |
| <a id="pgv060"></a>`PGV060` | error | R | No two versions of the same kind and name in a registry differ only in build metadata. | `/metadata/version` | {version} differs from {other} only in build metadata. | Increase the version. |
| <a id="pgv061"></a>`PGV061` | error | R | A version changes its state only by an allowed [transition](versioning.md#lifecycle), and only when its condition holds. | `/metadata/version` | The transition from {from} to {to} is not allowed{reason}. | {condition} |
| <a id="pgv062"></a>`PGV062` | error | R | A released version whose change from its previous version is [breaking](versioning.md#compatibility) does not satisfy `^P` of that previous version. | `/metadata/version` | The change from {previous} is breaking ({reason}), but {version} satisfies ^{previous}. | Release the change as {next}. |
| <a id="pgv063"></a>`PGV063` | error | E, R | A channel pointer — the version of a channel, the `version` of its `canary` or its `shadow` ([H-ROLL-1](../semantics/host/rollouts.md#the-canary-and-the-shadow-of-a-channel)) — that moves — one whose version differs from the one the channel of the environment points to there, or a channel the environment does not have yet; without a record of the pointers, as in a validation case, every pointer — points to a version that exists, is not retired, is `released` or `deprecated` — or `verified`, where the policy of the environment allows unreleased versions — and satisfies the policy of the environment, every gate of it but `drift` for a canary of more than 0 % and less than 100 % and for a shadow ([H-ROLL-1](../semantics/host/rollouts.md#the-canary-and-the-shadow-of-a-channel)). | the channel pointer: the pointer of the channel when it is a version alone, and otherwise its `version`, its `canary/version` or its `shadow`, each checked on its own | The channel '{channel}' of '{name}' cannot point to {version}: {reason}. | Point the channel to a version that {condition}. |
| <a id="pgv064"></a>`PGV064` | warning | E, R | A channel does not point to a deprecated version, as its version, its canary version or its shadow version. | the channel pointer: the pointer of the channel when it is a version alone, and otherwise its `version`, its `canary/version` or its `shadow`, each checked on its own | The channel '{channel}' of '{name}' points to the deprecated version {version}. | Point the channel to a released version. |
| <a id="pgv065"></a>`PGV065` | error | P | The descriptor of a package is the file `processgrid.yaml` at its root, and no other file of the package is a `Package` manifest. | `""` of the misplaced file | A Package manifest is only the file processgrid.yaml at the root of the package. | Move the descriptor to processgrid.yaml at the root. |
| <a id="pgv066"></a>`PGV066` | error | P | Every path in `manifests` exists in the package. | the path | The path '{path}' does not exist in the package. | Correct the path, or remove it. |
| <a id="pgv067"></a>`PGV067` | error | — | A package does not depend on itself, directly or through other packages. | the entry of `dependencies` that closes the cycle | The package depends on itself through {cycle}. | Remove the dependency that closes the cycle. |
| <a id="pgv068"></a>`PGV068` | error | P | The dependencies can be [resolved](manifests/package.md#dependencies): for every package of the graph a version satisfies every range on it. | the entry of `dependencies` | No version of '{package}' satisfies {ranges}. | Widen one of the ranges, or publish a version that satisfies them. |
| <a id="pgv069"></a>`PGV069` | error | — | Every name in `exports` names a manifest of that kind in the package. | the name | The package holds no {kind} named '{name}'. | Export a manifest of the package: {candidates}. |
| <a id="pgv070"></a>`PGV070` | error | — | No two packages visible to a manifest export a manifest of the same kind and name. | the entries of `dependencies` of the packages | '{package}' and '{other}' both export the {kind} '{name}'. | Depend on only one of them. |
| <a id="pgv071"></a>`PGV071` | error | — | Every name that a package declares — in `effects`, `triggerTypes`, `connectionTypes` and `adapters` — and every effect of a package that a manifest uses has the name of the declaring package as its namespace; no package declares a name without a namespace. | the name | '{name}' is not in the namespace of the package '{package}'. | Name it '{package}/{local}'; replacement. |
| <a id="pgv072"></a>`PGV072` | error | P | A package contains no symbolic link. | `""` of the descriptor | The package contains the symbolic link '{path}'. | Replace the link with the file it points to. |
| <a id="pgv073"></a>`PGV073` | error | P | The lockfile, when present, names the package in `package`; lists every package of the dependency graph and no other, each with a version that satisfies every range on it; and lists every reference to a manifest of another package, with the version it resolves to. | the offending member of the lockfile | The lockfile does not match the package: {reason}. | Write the lockfile again. |
| <a id="pgv074"></a>`PGV074` | error | — | No two entries of `references` of a lockfile have the same `from`, `kind` and `reference`. | the second entry | The reference '{reference}' of '{from}' is recorded twice. | Remove one of the entries. |
| <a id="pgv075"></a>`PGV075` | error | P | Every digest in the lockfile is the digest of the content it names. | the `digest` | The content of '{name}' has the digest {actual}, not {digest}. | Restore the content, or write the lockfile again. |
| <a id="pgv121"></a>`PGV121` | error | — | The root of the configuration schema of a declared adapter is a closed record. | the `configuration` of the declaration | The configuration of the adapter '{adapter}' is not a closed record. | Write the configuration as an object with 'additionalProperties: false'. |

### Further rules of processes

| Code | Severity | Needs | Rule | At | Message | Fix |
| --- | --- | --- | --- | --- | --- | --- |
| <a id="pgv076"></a>`PGV076` | error | — | A `parallel` step has at least two branches. | `branches` | A parallel step needs at least two branches; it has {count}. | Add a branch, or replace the step by its one branch. |
| <a id="pgv077"></a>`PGV077` | error | — | An `end` step has exactly one of `output` and `fail`. | the step | The end step has {reason}. | Give it either output or fail. |
| <a id="pgv078"></a>`PGV078` | error | — | A process with a `state` has an `initialState`. | `/spec` | The process has a state type but no initialState. | Add initialState with a value of the state type. |
| <a id="pgv079"></a>`PGV079` | error | — | A process without a `state` has no `initialState` and no `set` step. | the `initialState` or the step | The process has no state type, so {member} has nothing to set. | Declare a state type, or remove {member}. |
| <a id="pgv080"></a>`PGV080` | error | — | The state type is a closed record. | `/spec/state` | The state type is not a closed record. | Write the state as an object with properties and 'additionalProperties: false'. |
| <a id="pgv081"></a>`PGV081` | error | — | Every key of `assign` is a field of the state type. | the key | '{name}' is not a field of the state. | Assign a field of the state: {candidates}; replacement when one is closest. |
| <a id="pgv082"></a>`PGV082` | error | — | Every error type in `retryOn` is one the step can fail with: a core error type or, for a `subprocess` step, an error type its process declares. | the entry | The step cannot fail with '{error}'. | Name an error type the step can fail with: {candidates}. |
| <a id="pgv083"></a>`PGV083` | error | — | Every failure in an `end` or an `onError` names an error type the process declares in `errors`. | the `error` | The process does not declare the error type '{error}'. | Declare '{error}' in errors, or use a declared type: {candidates}. |
| <a id="pgv084"></a>`PGV084` | error | — | No name of `errors` is the name of a [core error type](../semantics/events.md#errors). | the key | '{error}' is a core error type and cannot be declared. | Choose another name, such as '{suggestion}'. |
| <a id="pgv085"></a>`PGV085` | error | — | A duration that must be greater than zero is: the `timeout` of a step, a `backoff` `delay` and `maxDelay`, the `timeout` of an escalation, the `interval` of a schedule and of a `condition` trigger, the `timeout` of an `api` trigger, the `window` of a `drift` gate, the `window` of the `canary` analysis of a policy. | the duration | The duration must be greater than zero. | Write a positive duration. |
| <a id="pgv086"></a>`PGV086` | error | — | A `maxDelay` is not less than the `delay` beside it. | the `maxDelay` | maxDelay {maxDelay} is less than delay {delay}. | Make maxDelay at least {delay}; replacement. |
| <a id="pgv118"></a>`PGV118` | error | — | The identifiers that the first visit of a reachable step needs are within their [bounds](../semantics/events.md#identifiers): its activation, with every visit 1 and every item index 0, has at most 1024 characters; every timer identifier it can start, with turn 1 and the first retry, `retry-2`, at most 1100; and its idempotency keys, with a run identifier of 128 characters, turn 1 and index 0, at most 1300. | the step | The {identifier} of the first visit of '{id}' has {length} characters, more than its bound of {bound}. | Shorten the identifiers of '{id}', of the map and parallel steps around it and of their branches, or nest fewer map and parallel steps. |

### Further rules of skills and agents

| Code | Severity | Needs | Rule | At | Message | Fix |
| --- | --- | --- | --- | --- | --- | --- |
| <a id="pgv087"></a>`PGV087` | error | — | The `id` of every element of a composite skill is unique in the chain. | the `id` | The element identifier '{id}' is used again at {other}. | Rename one of the elements. |
| <a id="pgv088"></a>`PGV088` | error | P | Every placeholder of a prompt template names a variable of `variables`. | the template, with `span` at the placeholder when it is inline | The placeholder '{name}' names no variable. | Add '{name}' to variables, or correct the placeholder: {candidates}. |
| <a id="pgv089"></a>`PGV089` | warning | P | Every variable of a prompt implementation is named by a placeholder. | the variable | No placeholder names the variable '{name}'. | Use '{{ {name} }}' in the template, or remove the variable. |
| <a id="pgv090"></a>`PGV090` | error | — | The `function` of a code implementation has the form its runtime requires ([Code](manifests/skill.md#code)): for `python` names separated by `.`; for `typescript` one name; for `dotnet` the full name of a type and the name of a method, separated by `.`, with `+` only between the names of types; for `java` the binary name of a class and the name of a method, separated by `.`, with no `+`. | `function` | '{function}' is not a function of the runtime '{runtime}': {reason}. | Name a function in the form {form}. |
| <a id="pgv091"></a>`PGV091` | error | N | An engine that does not support the `runtime` of a code implementation reports the skill and does not accept it. | `runtime` | This engine cannot run skills of the runtime '{runtime}'. | Run the skill on an engine that supports '{runtime}', or call it remotely. |
| <a id="pgv092"></a>`PGV092` | error | — | The `adapter` of a remote implementation names an adapter declared in the `adapters` of a package available to the skill ([Adapters](manifests/package.md#adapters)). | `adapter` | No available package declares the adapter '{adapter}'. | Depend on the package that declares '{adapter}', or use a declared adapter: {candidates}. |
| <a id="pgv093"></a>`PGV093` | error | — | The `configuration` of a remote implementation, `{}` when it is left out, is valid against the configuration schema of its adapter. | the offending location inside the configuration, or the implementation when it is left out | The configuration is not valid for the adapter '{adapter}': {reason}. | {schemaFix} |
| <a id="pgv119"></a>`PGV119` | error | — | A code implementation has exactly one of `source` and `artifact`. | the implementation | The code implementation has {reason}. | Name the code either as files of the package in source or as an artifact with its digest. |
| <a id="pgv120"></a>`PGV120` | error | — | The `artifact` of a code implementation has a `module` when its runtime is `python` or `typescript`, and has none when it is `dotnet` or `java`. | the `artifact` when the module is missing, the `module` otherwise | {reason} | {fix} |
| <a id="pgv094"></a>`PGV094` | error | — | A name appears in at most one entry of the `skills` of an agent, whatever the ranges. | the second entry | '{name}' is listed more than once. | Keep one entry for '{name}'. |
| <a id="pgv095"></a>`PGV095` | error | N | The engine can account cost in the currency of `budget.cost` of an agent. | `budget/cost/currency` | This engine cannot account cost in {currency}. | Give the budget in a currency the engine accounts in: {candidates}. |

### Further rules of triggers and environments

| Code | Severity | Needs | Rule | At | Message | Fix |
| --- | --- | --- | --- | --- | --- | --- |
| <a id="pgv096"></a>`PGV096` | error | E | A channel that a manifest names — the `channel` of a trigger's target, the channel of a suite's `baseline` — exists for that process or agent in the environment. | the `channel` | The environment has no channel '{channel}' for '{name}'. | Name an existing channel: {candidates}. |
| <a id="pgv097"></a>`PGV097` | error | — | `timeZone` names a zone of the IANA time zone database. | `timeZone` | '{zone}' is not a zone of the IANA time zone database. | Name a zone such as 'Europe/Lisbon'; replacement when one is closest. |
| <a id="pgv098"></a>`PGV098` | error | — | Every field of a `cron` expression is within its range, every range has its lower end first, and every step is greater than zero. | `cron`, with `span` at the field | The field {field} of the cron expression {reason}. | Write the field within {range}. |
| <a id="pgv099"></a>`PGV099` | warning | — | The `at` of a `once` schedule lies in the future when the trigger is deployed. This rule reads the time of the deployment, and only this rule does. | `at` | The only firing at {at} has passed; the trigger never fires. | Give a time in the future, or remove the trigger. |
| <a id="pgv100"></a>`PGV100` | error | — | Every identifier in the `steps` of a `state` trigger names a step of its process, and a `human` step for the events of tasks. | the identifier | {reason} | Name a step of '{process}': {candidates}. |
| <a id="pgv101"></a>`PGV101` | warning | — | A `state` trigger does not target the process it watches on an event that every run of that process produces. | `/spec/target` | The trigger starts a run of '{process}' on every run of it; runs would start without end. | Filter the event, or target another process. |
| <a id="pgv102"></a>`PGV102` | error | — | The `channel` of a `channel` trigger names a trigger type declared by a package available to the trigger. | `channel` | No available package declares the trigger type '{type}'. | Depend on the package that declares '{type}'. |
| <a id="pgv103"></a>`PGV103` | error | — | The `config` of a `channel` trigger is valid against the configuration schema of its declaration. | the offending location | The configuration is not valid for '{type}': {reason}. | {schemaFix} |
| <a id="pgv104"></a>`PGV104` | error | — | The context schema of a declared trigger type is a record. | the `context` | The context of the trigger type '{type}' is not a record. | Write the context as an object with properties. |
| <a id="pgv105"></a>`PGV105` | error | E | Every user and group in the `allowed` of a `manual` trigger exists in the environment ([Principals](manifests/environment.md#principals)). | the entry | {principal} does not exist in the environment. | Name an existing user or group. |
| <a id="pgv106"></a>`PGV106` | error | E | When a policy of the environment has a `drift` gate, the environment's `payloadCapture` keeps the inputs and outputs of runs in full. | `/spec/payloadCapture` of the environment | The drift gate of '{policy}' needs inputs and outputs kept in full. | Set payloadCapture to full for inputs and outputs. |
| <a id="pgv122"></a>`PGV122` | error | E | Every assignee of a `human` step and of its escalation that is written literally, not as an expression, is a principal that exists in the environment ([Principals](manifests/environment.md#principals)). | the assignee | {principal} does not exist in the environment. | Name an existing user or group: {candidates}. |

### Further rules of suites and policies

| Code | Severity | Needs | Rule | At | Message | Fix |
| --- | --- | --- | --- | --- | --- | --- |
| <a id="pgv107"></a>`PGV107` | error | P | The dataset of a suite is in JSON Lines and holds at least one record. | `/spec/dataset` | The dataset {reason}. | Write one JSON object per line, at least one. |
| <a id="pgv108"></a>`PGV108` | error | P | Every record of the dataset is valid under the [record schema](../schemas/evals/record.schema.json). | `/spec/dataset`; the message names the line | Line {line} of the dataset is not a valid record: {reason}. | {schemaFix} |
| <a id="pgv109"></a>`PGV109` | error | P | The identifiers of the records of a dataset are unique. | `/spec/dataset` | The record identifier '{id}' is used on lines {lines}. | Give each record its own identifier. |
| <a id="pgv110"></a>`PGV110` | error | P | The `input` of every record is valid against the input type of the target, and its `expected`, when present, against the output type of the target. | `/spec/dataset`; the message names the line | Line {line}: the {member} is not valid for '{target}': {reason}. | {schemaFix} |
| <a id="pgv111"></a>`PGV111` | error | — | The skill of a model-judged metric is a prompt skill. Its effects are the subject of [PGV051](#pgv051) and [PGV056](#pgv056). | the metric's `uses` | The model-judged metric '{skill}' is not a prompt skill. | Use a prompt skill as the judge of the metric. |
| <a id="pgv112"></a>`PGV112` | error | — | A suite with a model-judged metric has a `judge`. | `/spec` | The suite has a model-judged metric but no judge. | Add a judge with a connection of the type model-provider. |
| <a id="pgv113"></a>`PGV113` | error | — | The `currency` of `costPerCase` is a code that ISO 4217 assigns. | the `currency` | '{currency}' is not a currency code of ISO 4217. | Use an ISO 4217 code such as 'EUR'. |
| <a id="pgv114"></a>`PGV114` | error | — | At most one policy applies to an environment. | the name in `environments` of each policy | The environment '{environment}' is also named by the policy '{other}'. | Name the environment in one policy only. |
| <a id="pgv115"></a>`PGV115` | error | — | The `metrics` of a `drift` gate name metrics of its suite. | the entry | The suite '{suite}' has no metric '{metric}'. | Name a metric of '{suite}': {candidates}. |
| <a id="pgv116"></a>`PGV116` | error | — | A `performance` gate has at least one threshold: `latency` or `maxErrorRate`. | the gate | The performance gate has no threshold. | Add latency or maxErrorRate. |
| <a id="pgv117"></a>`PGV117` | error | — | A policy with a `drift` gate has an `evaluation` gate that lists the suite of the drift gate. | the `drift` gate | The drift gate's suite '{suite}' is not in an evaluation gate. | List '{suite}' in the evaluation gate. |

## Rules by kind

The codes that each kind can be reported with, beyond the rules of reading, schema validity and types ([PGV001](#pgv001)–[PGV011](#pgv011)), identity and references ([PGV012](#pgv012)–[PGV020](#pgv020)) and edges ([PGV021](#pgv021)–[PGV023](#pgv023)), which apply to every kind that has the positions they name.

| Kind | Codes |
| --- | --- |
| [`Process`](manifests/process.md) | [PGV024](#pgv024)–[PGV036](#pgv036), [PGV076](#pgv076)–[PGV086](#pgv086), [PGV118](#pgv118), [PGV122](#pgv122) |
| [`Skill`](manifests/skill.md) | [PGV025](#pgv025), [PGV027](#pgv027), [PGV036](#pgv036), [PGV037](#pgv037), [PGV043](#pgv043)–[PGV046](#pgv046), [PGV050](#pgv050)–[PGV052](#pgv052), [PGV087](#pgv087)–[PGV093](#pgv093), [PGV119](#pgv119), [PGV120](#pgv120) |
| [`Agent`](manifests/agent.md) | [PGV036](#pgv036), [PGV044](#pgv044), [PGV050](#pgv050), [PGV055](#pgv055), [PGV094](#pgv094), [PGV095](#pgv095) |
| [`Connection`](manifests/connection.md), and declarations of connection types | [PGV037](#pgv037)–[PGV042](#pgv042), [PGV048](#pgv048), [PGV049](#pgv049), [PGV071](#pgv071) |
| [`Trigger`](manifests/trigger.md), and declarations of trigger types | [PGV056](#pgv056), [PGV085](#pgv085), [PGV096](#pgv096)–[PGV105](#pgv105) |
| [`Environment`](manifests/environment.md) | [PGV041](#pgv041), [PGV047](#pgv047), [PGV050](#pgv050), [PGV053](#pgv053), [PGV054](#pgv054), [PGV063](#pgv063), [PGV064](#pgv064), [PGV105](#pgv105), [PGV106](#pgv106), [PGV122](#pgv122) |
| [`Package`](manifests/package.md) and the lockfile | [PGV065](#pgv065)–[PGV075](#pgv075), [PGV121](#pgv121) |
| [`EvalSuite`](manifests/eval-suite.md) | [PGV056](#pgv056), [PGV057](#pgv057), [PGV096](#pgv096), [PGV107](#pgv107)–[PGV113](#pgv113) |
| [`Policy`](manifests/policy.md) | [PGV085](#pgv085), [PGV106](#pgv106), [PGV114](#pgv114)–[PGV117](#pgv117) |
| [Versions](versioning.md) of every versioned kind | [PGV058](#pgv058)–[PGV064](#pgv064) |
