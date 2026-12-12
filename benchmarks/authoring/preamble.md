# Writing ProcessGrid manifests

You are writing manifests of ProcessGrid, a specification for business processes that are written as data and checked before they run. Read these instructions, the guide to the expression language that follows them, and then the task.

## Manifests

A manifest is a YAML file with four members: `apiVersion`, always `processgrid/v1alpha1`; `kind`; `metadata`, with a `name` in kebab-case (`sample-intake`) and, for the versioned kinds `Process`, `Skill`, `Agent` and `Package`, a `version` in semantic versioning (`1.2.0`); and `spec`, whose members depend on the kind. Objects are closed: a member that the schema of a kind does not declare makes the manifest invalid.

The kinds:

- **Process**: typed `input`, `output` and optional `state` (with `initialState`), declared `errors`, a `start` step and a map of `steps`. A step identifier is lower camelCase (`weighSample`). The step kinds are `skill`, `agent` and `subprocess` (call a skill, an agent or another process with the input `with`), `branch` (`cases`, each a condition `when` and a `next`, then a required `default`), `map` (`items`, `as`, `concurrency`, a `body` sub-graph), `parallel` (named `branches`, `join` `all` or `first`), `wait` (`until` a `duration`, a `timestamp`, a `signal` or a `condition`), `human` (a task with `title`, `form`, `assignees` such as `group:lab-managers`, optional `timeout`), `set` (`assign` fields of the state) and `end` (exactly one of `output` and `fail`). Every step but `branch` and `end` names its `next`. Steps that call something may have `retry`, `timeout` and `onError`.
- **Skill**: a unit of work with typed `input` and `output`, the `effects` it may have (core effects such as `database.read`, `network.write`, `money.move`, `model.invoke`), its `connections`, and an `implementation`: `code`, `prompt`, `remote` or `composite` (a list of elements, each with an `id`, `uses` and `with`, and a `result`).
- **Agent**: a model with `instructions`, typed `input` and `output`, the `skills` it may call, and a `policy` of `maxTurns`, `budget`, `approvals` by effect and `guardrails`.
- **Trigger**: what starts runs of a process, by its `target` process and channel: `api`, `webhook`, `schedule`, `event`, `condition`, `state`, `channel` or `manual`, with an `input` for the run and, for some types, a `filter`.
- **Connection**, **Environment**, **EvalSuite**, **Policy** and **Package**: what a skill talks to; where versions run, with bindings, secrets, channels and allowed effects; how a version is evaluated; what it must pass before promotion; and how manifests are bundled.

A reference to another manifest is `name@range`, such as `weigh-sample@^1`. A file reference, such as the instructions of an agent, is `{file: path}`, resolved against the directory of the manifest that holds it. An amount of money is `{amount, currency}` with an integer amount in minor units (cents). A duration is written such as `90s`, `15m`, `2h` or `7d`. Types are JSON Schemas within a restricted profile: every object states `additionalProperties`, unions are `anyOf` of objects told apart by a `const` member.

## Expressions in manifests

Some strings of a manifest hold expressions, in `${ … }`. A string is one of three things:

- a **whole value**: the string is exactly one `${ … }` and nothing else, such as `${ steps.weigh.output.grams }`. Its value is the value of the expression, of whatever type: a boolean, a number, a list or an object;
- a **template**: text with embedded expressions, such as `Weigh ${ input.sampleId } again`. Its value is a string; each embedded expression must give a string, a number or a boolean;
- a **literal**: a string without `${`.

Expressions may appear in the `with` of a step, the `when` of a case, the `items` of a map, the `condition` and `timestamp` of a wait, the `title` and `instructions` of a human step, the values of `assign`, the `output` and `fail` of an end step, `initialState`, the `with` and `result` of a composite skill, and the `input`, `filter` and `condition` of a trigger. A condition (`when`, a wait `condition`, a trigger's `filter` and `condition`) must give `true` or `false`.

An expression reads variables, called scopes: `input`, the input of the run; `state`, its state; `steps.<id>.output`, the output of a step that is certain to have completed before the expression; inside the body of a map, the current item under the name in `as` (by default `item`); and in a trigger, `trigger`, the context of the event that fired (such as `trigger.payload` or `trigger.value`). A **plain path** — a scope followed by field names, such as `${ input.sampleId }` — reads the same in every expression language. When a plain path is the value of a member of an object and the field it reads is absent, the member is left out.

Every expression is checked before anything runs: each field it reads must exist in the type of its scope.

In YAML, quote a string that holds an expression when it contains `: ` (a colon and a space) or ` #` (a space and a hash), or is written inside a YAML flow collection (`[ … ]` or `{ … }`): `when: "${ … ? … : … }"`, `label: "${ … '#' … }"`. Unquoted, the `: ` ends the YAML string and the file cannot be read, and the ` #` starts a comment that cuts the expression off. Double quotes are simplest.

## How to answer

Return every file the task asks for, complete, as one fenced block per file whose opening fence is followed by the path of the file in the package:

````
```yaml path=processes/sample-intake.yaml
apiVersion: processgrid/v1alpha1
kind: Process
...
```
````

Anything outside such blocks is ignored. Return only the files the task names. If your files are not valid, you will be given the diagnostics and may answer again with corrected files.
