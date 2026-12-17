# Process

A `Process` manifest describes a business process as a typed graph of steps over a typed state. A run of a process starts at one step, follows the graph from step to step and ends at an `end` step, with an output or with a typed failure. The schema is [`process.schema.json`](../../schemas/process.schema.json); each of the ten step kinds has its own schema in [`schemas/steps/`](../../schemas/steps/). The definitions that the step schemas share — step identifiers, sub-graphs, typed failures and the step policy — are in the `$defs` of `process.schema.json`, because no other kind uses them.

The chapter is normative. The key words MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT, SHOULD, SHOULD NOT, RECOMMENDED, NOT RECOMMENDED, MAY and OPTIONAL are to be interpreted as described in BCP 14 ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) when, and only when, they appear in all capitals. It builds on the [shared definitions](common.md); what this chapter calls a static rule is checked before anything runs, as that chapter describes. How a run is executed — its events, commands and the interpreter — is defined in [`semantics/`](../../semantics/README.md); this chapter defines what a process means, and the semantics define how an engine records it.

The examples come from one laboratory that receives, weighs and analyses samples. Complete processes are in [`examples/valid/process/`](../../examples/valid/process/).

## Contents

- [The manifest](#the-manifest)
- [Steps and their identifiers](#steps-and-their-identifiers)
- [Scopes of expressions](#scopes-of-expressions)
- [Typed failures](#typed-failures)
- [The step policy](#the-step-policy)
- [The step kinds](#the-step-kinds)
- [Static rules](#static-rules)

## The manifest

`Process` is a versioned kind: its `metadata` has a required `version` ([Metadata](common.md#metadata)).

```yaml
apiVersion: processgrid/v1alpha1
kind: Process
metadata:
  name: sample-intake
  version: 1.0.0
spec:
  input: {type: object, properties: {sampleId: {type: string}}, required: [sampleId], additionalProperties: false}
  output: {type: object, properties: {accepted: {type: boolean}}, required: [accepted], additionalProperties: false}
  start: weigh
  steps:
    weigh:
      kind: skill
      uses: weigh-sample@^1.2
      with:
        sampleId: ${ input.sampleId }
      next: done
    done:
      kind: end
      output:
        accepted: ${ steps.weigh.output.grams > 0.5 }
```

| Member of `spec` | Required | Meaning |
| --- | --- | --- |
| `input` | yes | The [type](common.md#types) of the input of a run. |
| `output` | yes | The type of the output of a run that completes. |
| `state` | no | The type of the state of a run, an object that `set` steps change. A process without it has no state. |
| `initialState` | with `state` | The state at the start of a run. Its expressions may read `input` and nothing else. |
| `errors` | no | The error types the process defines; see [Typed failures](#typed-failures). |
| `start` | yes | The identifier of the step a run begins with. |
| `steps` | yes | A map from step identifier to step. |

## Steps and their identifiers

A **step identifier** is a lower camelCase identifier: a lower-case letter followed by letters and digits, at most 63 characters, matching `^[a-z][a-zA-Z0-9]*$`. `weighSample` and `review2` are identifiers; `weigh-sample`, `WeighSample` and `weigh_sample` are not. Because an identifier is an identifier of the [expression profile](../../profiles/expression-cel.md#lexis), `steps.<id>.output` always parses: a hyphen would read as a subtraction.

A step is an object discriminated by `kind`, one of `skill`, `agent`, `branch`, `map`, `parallel`, `subprocess`, `wait`, `human`, `set` and `end`. Every step MAY have a `description` for a human reader. Each kind declares its own members and no others: a member of another kind, such as `cases` on a `skill` step, makes the manifest invalid, and the diagnostic points at that member. The diagnostic is the code of `additionalProperties` (`PGS005`) at the step that carries the member.

A **graph** is a `start` and a map of `steps`. The process has one graph, at the top of `spec`; a `map` step has one more, its `body`, and a `parallel` step has one for each branch. Every step but a `branch` and an `end` names the step that follows it in `next`; a `branch` routes by its cases; an `end` ends its graph. A `next`, a `default`, the `next` of a case and an `onError` that routes name a step of the graph they are written in. A sub-graph is entered only through its `start` and left only through its `end` steps.

A step **completes** with an output, which later steps read as `steps.<id>.output`, or **fails** with a [typed failure](#typed-failures). Kinds that do not produce a value — `branch`, `set` — complete with no output, and their identifiers do not appear in the scope `steps`.

## Scopes of expressions

Members that may hold expressions are listed with each kind. The variables an expression of a step can read, and their types, are given by the function [`scope`](../validation.md#scope-introspection) of static validation, which is their one definition. In short:

- `input`, everywhere in the process;
- `state`, everywhere in a process that has a state type, as it is when the expression is evaluated;
- `steps`, with `steps.<id>.output` for every step certain to have completed with an output on every path to the expression, the steps of enclosing graphs included, and `steps.<id>.error`, the failure of a step, where the run is certain to have arrived through that step's `onError`;
- inside the body of a `map`, the current item, under the name given in `as`, by default `item`.

The scope `trigger` is not visible in a process: a trigger passes what a run needs as the input.

## Typed failures

A **typed failure** is an error type and, optionally, a message for a human reader and a payload:

```yaml
fail:
  error: sample-rejected
  message: Sample ${ input.sampleId } was rejected.
  payload:
    reason: ${ steps.review.output.reason }
```

An **error type** is a kebab-case name such as `sample-rejected`, optionally preceded by the name of a package and `/`, such as `lab-instruments/balance-offline`. Error types come from three places:

- the process itself declares the types it can fail with in `errors`, each with a `description` and, optionally, the type of its `payload`;
- a skill, an agent or a process that a step calls has error types of its own, declared by its kind, and a step that calls it can fail with them;
- the **core error types** are defined by the specification and listed, in one place, in [the semantics](../../semantics/events.md#errors): among them `timeout`, the failure of a step whose [timeout](#the-step-policy) has passed, and the failures an engine reports for a step it could not run as written, such as `expression-error` or `input-invalid`.

A `message` is a literal, a template or one whole value, which has a type that a template can embed: a string, a number, a boolean or a value of a string enumeration; it is written as a template writes it. A list, an object, or a value that may be `null` is a static error ([PGV023](../validation.md#text-positions)).

The payload of a failure has the payload type of its error type; an error type without a payload type has no payload. A run that fails ends with a typed failure of an error type the process declares, so that a caller — a `subprocess` step or the caller of an API — can handle every failure by its type. A run fails in two ways: an `end` step with `fail`, and an `onError` that gives a failure. A step failure that no `onError` handles fails the run with the failure of the step unchanged; if its error type is not one the process declares, a caller sees an error type it was not told about, so a process SHOULD handle the failures of its steps that it does not declare.

## The step policy

The kinds that do work outside the graph share a policy. The table says which member applies to which kind:

| Member | `skill`, `agent`, `subprocess` | `map`, `parallel`, `wait`, `human` |
| --- | --- | --- |
| `retry` | yes | no |
| `timeout` | yes | yes |
| `onError` | yes | yes |

**`retry`** repeats a failed attempt. `maxAttempts` is the largest number of attempts, the first included, from 1 to 100. `backoff` gives the delay before the second attempt (`delay`), the factor by which it grows (`multiplier`, from 1 to 10, default 1) and its upper bound (`maxDelay`); without `backoff` the next attempt follows at once. `retryOn` lists the error types after which another attempt is made; a failure of another type ends the attempts. Without `retryOn` every failure is retried. Retrying is not offered for kinds whose attempts would repeat a person's work or a whole sub-graph.

**`timeout`** is a [duration](common.md#durations), greater than zero, counted from the start of the step to its result, across all attempts. When it passes, the step is cancelled and fails with the error type `timeout`. For a `human` step, `onTimeout` decides first what the timeout means; see [`human`](#human).

**`onError`** decides what follows a step that fails after its last attempt:

- a step identifier routes the run to that step, which reads the failure in `steps.<id>.error`: `onError: reportFault`;
- a typed failure fails the run with that failure instead: `onError: {error: classification-failed}`. Its expressions may read the failure of the step in `steps.<id>.error`.

Without `onError`, the run fails with the failure of the step. Inside a sub-graph, failing means failing the sub-graph, which fails the step that holds it.

## The step kinds

### `skill`

Invokes one version of a skill and completes with its output. Schema: [`steps/skill.schema.json`](../../schemas/steps/skill.schema.json).

| Member | Required | Meaning |
| --- | --- | --- |
| `uses` | yes | The skill, as a [reference](common.md#references-to-manifests) `name@range`. |
| `with` | no | The input of the skill; strings in it may hold expressions. Without it the input is the empty object. |
| `next`, `retry`, `timeout`, `onError` | `next` | See above. |

### `agent`

Runs one version of an agent with an input until it produces its output, and completes with that output. Every model call and tool call of the agent is recorded inside the step, so that a run resumed after a crash does not repeat a completed call. Members as for `skill`, with `uses` naming an `Agent`. Schema: [`steps/agent.schema.json`](../../schemas/steps/agent.schema.json).

### `branch`

Routes the run on conditions. `cases` is a non-empty list of objects with a condition `when`, a boolean whole-value [expression](common.md#expressions-templates-and-plain-paths), and a `next`. The conditions are evaluated in order, and the run goes to the `next` of the first that is true; when none is, it goes to `default`, which is required. A `branch` has no `next` of its own, no output and no side effect. Schema: [`steps/branch.schema.json`](../../schemas/steps/branch.schema.json).

### `map`

Runs a sub-graph once for each item of a list. Schema: [`steps/map.schema.json`](../../schemas/steps/map.schema.json).

| Member | Required | Meaning |
| --- | --- | --- |
| `items` | yes | A whole-value expression whose value is a list. |
| `as` | no | The name of the scope under which the body reads the current item; by default `item`. |
| `concurrency` | yes | The largest number of items whose body runs at the same time: a positive integer, or `unbounded` to say explicitly that there is no limit. There is no default. |
| `body` | yes | The sub-graph that runs for each item. |
| `next`, `timeout`, `onError` | `next` | See above. |

Each item runs the body in its own iteration: the steps of the body complete once per item, and inside the body `steps` holds the steps of the current iteration. The output of the `end` step an iteration reaches is the result for that item. The `map` step completes when every item has its result, with the list of the results in the order of the items; an empty list completes at once with an empty list. When an iteration fails, the iterations still running are cancelled and the `map` step fails with that failure.

### `parallel`

Runs two or more named branches at the same time and joins them. Schema: [`steps/parallel.schema.json`](../../schemas/steps/parallel.schema.json).

| Member | Required | Meaning |
| --- | --- | --- |
| `branches` | yes | A map from the name of each branch, a lower camelCase identifier, to its sub-graph. |
| `join` | no | `all` (the default) or `first`. |
| `next`, `timeout`, `onError` | `next` | See above. |

With `join: all` the step completes when every branch has completed, with an object that holds the output of each branch under its name; when a branch fails, the others are cancelled and the step fails with that failure. With `join: first` the step completes when the first branch completes, with an object whose `branch` is the name of that branch and whose `output` is its output; the others are cancelled, and the step fails only when every branch has failed, with the failure of the last. Branches share the state of the run: a `set` step in one branch is seen by the expressions of the others after it.

### `subprocess`

Starts a run of another process, a child of this run. Schema: [`steps/subprocess.schema.json`](../../schemas/steps/subprocess.schema.json).

| Member | Required | Meaning |
| --- | --- | --- |
| `uses` | yes | The process, as `name@range`. |
| `with` | no | The input of the child run. Without it the input is the empty object. |
| `mode` | no | `sync` (the default) or `detached`. |
| `next`, `retry`, `timeout`, `onError` | `next` | See above. |

A `sync` call waits for the child run and completes with its output, or fails with its typed failure, whose error type is one the child process declares. A `detached` call completes as soon as the child run has started, with an object whose `runId` is the identifier of the child run; the child then runs on its own, its result does not reach this run, and cancelling this run does not cancel it. In a detached call `retry` and `timeout` apply to starting the child only.

### `wait`

Suspends the run until exactly one thing happens. `until` is an object discriminated by `type`; it has exactly the members of its form. Schema: [`steps/wait.schema.json`](../../schemas/steps/wait.schema.json).

| `until.type` | Member | The wait ends when | Output |
| --- | --- | --- | --- |
| `duration` | `duration`, a duration | that long after the step started | the empty object |
| `timestamp` | `timestamp`, an RFC 3339 date and time with an offset, or a whole-value expression whose value is a timestamp | that point in time is reached; at once if it has passed | the empty object |
| `signal` | `signal`, a kebab-case name, and optionally `payload`, its type | a signal of that name is sent to the run with a payload of that type | the payload of the signal |
| `condition` | `condition`, a boolean whole-value expression | the condition is true; it is evaluated when the step starts and again each time the state of the run changes | the empty object |

A signal sent while no step waits for it is kept by the run and ends the first wait for it that starts later. A signal whose payload does not have the payload type is rejected and ends no wait. A wait without a `payload` type accepts every payload, but its output then has no type, and no expression can read it ([`PGX217`](../../profiles/expression-cel.md#codes)): declare the type to use the payload. A suspended run holds no process and no memory. A `wait` MAY have a `timeout` and an `onError`, so that a wait for a signal or a condition does not last for ever.

### `human`

Creates a task for a person and suspends the run until it is answered. Schema: [`steps/human.schema.json`](../../schemas/steps/human.schema.json).

| Member | Required | Meaning |
| --- | --- | --- |
| `title` | yes | The title of the task as the assignees see it; it may be a template, or a whole value of a type that a template can embed ([PGV023](../validation.md#text-positions)). |
| `instructions` | no | What the assignees are asked to do; it may hold the same as `title`. |
| `form` | yes | The form type: the type of the answer. |
| `assignees` | yes | A non-empty list of users and groups who may answer. |
| `dueIn` | no | When the task is due, counted from its creation. |
| `timeout` | no | How long the task may wait for an answer. |
| `onTimeout` | no | What happens when the timeout passes. |
| `next`, `onError` | `next` | See above. |

An **assignee** is `user:` followed by the identifier of a user, `group:` followed by the identifier of a group, or a whole-value expression whose value is such a string: `user:avery.lab`, `group:lab-technicians`, `${ input.submittedBy }`. An identifier begins with a letter or a digit and consists of letters, digits, `.`, `_`, `@`, `+` and `-`. Which users and groups exist is defined by the [principals](environment.md#principals) of the environment the run executes in, against which every assignee is resolved. Any one assignee may claim the task; a claimed task may be delegated to another user; an answer by a member of a group counts as an answer by the group.

The answer is validated against the form type and recorded with who gave it; an answer that does not have the form type is rejected and the task stays open. The step completes with the answer as its output.

When `dueIn` passes without an answer, the task is overdue: that is recorded and can start a [`state` trigger](trigger.md#state), and nothing else changes. When `timeout` passes without an answer, `onTimeout` decides, discriminated by `action`:

| `action` | Members | What happens |
| --- | --- | --- |
| `fail` (the default) | — | The task is closed and the step fails with the error type `timeout`; `onError` decides what follows. |
| `escalate` | `assignees`, `timeout` | The task is assigned to these assignees in place of the first, with a new timeout counted from the escalation. When it passes too, the step fails with the error type `timeout`. |
| `complete` | `answer` | The task is closed and the step completes with this answer, which has the form type and may hold expressions, as if an assignee had given it. |

### `set`

Changes the state of the run, without a side effect. `assign` maps the name of a top-level field of the state to its new value, which may hold expressions. Every expression reads the scopes as they were before the step; then the named fields are replaced at once, and the other fields keep their values. An assignment whose value is [absent](../../profiles/expression-cel.md#plain-paths), because it is a plain path such as `${ input.note }` to an optional field that is not there, is as if it had not been written: the field keeps the value it had, or stays missing. The resulting state MUST have the state type. A `set` step has no output. Schema: [`steps/set.schema.json`](../../schemas/steps/set.schema.json).

### `end`

Ends its graph. With `output`, the graph completes with that value, which may hold expressions: the run, when the step is in the graph of the process, or the iteration or branch, when it is in a sub-graph. With `fail`, a typed failure, the graph fails. An `end` step has exactly one of `output` and `fail`; the schema accepts either or neither, and the choice is a static rule ([PGV077](../validation.md#pgv077)). Schema: [`steps/end.schema.json`](../../schemas/steps/end.schema.json).

## Static rules

The static rules of a process — the rules beyond the schemas, checked before anything runs — are stated once, each with its code, severity, location, message and fix, in the catalogue of [static validation](../validation.md#the-catalogue). Every expression is checked in the variables that [`scope`](../validation.md#scope-introspection) gives at its place, with the codes of the [expression profile](../../profiles/expression-cel.md#codes). The rules that concern a process are:

- [PGV029](../validation.md#pgv029) — Step identifier is not unique.
- [PGV027](../validation.md#pgv027) — Step identifier is a keyword of the expression language.
- [PGV028](../validation.md#pgv028) — Name of the map item cannot be used.
- [PGV030](../validation.md#pgv030) — Route names no step.
- [PGV031](../validation.md#pgv031) — Route names a step of another graph.
- [PGV032](../validation.md#pgv032) — Step is not reachable.
- [PGV033](../validation.md#pgv033) — No end step is reachable.
- [PGV034](../validation.md#pgv034) — Loop in which nothing waits.
- [PGV035](../validation.md#pgv035) — Recursion of processes cannot end.
- [PGV076](../validation.md#pgv076) — Parallel step has fewer than two branches.
- [PGV077](../validation.md#pgv077) — End step does not have exactly one of output and fail.
- [PGV015](../validation.md#pgv015) — Reference or name resolves to no manifest.
- [PGV016](../validation.md#pgv016) — Reference names a manifest of another kind.
- [PGV021](../validation.md#pgv021) — Value is not assignable to the type that receives it.
- [PGV023](../validation.md#pgv023) — Expression does not have the type its position requires.
- [PGV024](../validation.md#pgv024) — Outputs of a sub-graph form no union (warning).
- [PGV078](../validation.md#pgv078) — State type without initialState.
- [PGV079](../validation.md#pgv079) — initialState or set step without a state type.
- [PGV080](../validation.md#pgv080) — State type is not a closed record.
- [PGV081](../validation.md#pgv081) — Assignment to a field the state does not have.
- [PGV025](../validation.md#pgv025) — Expression reads a step not certain to have completed.
- [PGV026](../validation.md#pgv026) — Expression reads a failure not known at its place.
- [PGV082](../validation.md#pgv082) — retryOn names an error the step cannot fail with.
- [PGV083](../validation.md#pgv083) — Failure names an undeclared error type.
- [PGV084](../validation.md#pgv084) — Declared error type is a core error type.
- [PGV085](../validation.md#pgv085) — Duration must be greater than zero.
- [PGV086](../validation.md#pgv086) — maxDelay is less than delay.
- [PGV118](../validation.md#pgv118) — Identifier of a first visit is too long.
- [PGV122](../validation.md#pgv122) — Assignee does not exist in the environment.
