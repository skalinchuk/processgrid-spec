# Documentation

The index of the specification: every chapter and every schema, with one line each, and an order in which to read them. This directory also holds the conventions, the chapters on manifests and the explanatory chapters.

The explanatory chapters are informative: they explain the specification and how to work on it, and they never add a requirement. Where a chapter and a normative part of the repository disagree, the normative part is right and the disagreement is a defect in the documentation.

Two parts of this directory are normative. The conventions are rules for how the repository is written and changed, they use the BCP 14 key words, and they bind every contribution. The chapters under [`manifests/`](manifests/) define manifests: each states the rules of the schemas it explains, including the static rules that a schema cannot express, and binds manifests and engines. The chapter [Versions of manifests](versioning.md), on the identity, digests, lifecycle and channels of versions, is normative in the same way.

A test of the checker, `tools/tests/test_index.py`, reads this file and fails when a chapter or a schema of the repository has no link here.

## Contents

- [Reading order](#reading-order)
- [Conventions and versions](#conventions-and-versions)
- [Manifests](#manifests)
- [Semantics](#semantics)
- [Profiles](#profiles)
- [Conformance](#conformance)
- [The control API](#the-control-api)
- [Schemas](#schemas)
- [The worked example](#the-worked-example)
- [What belongs here](#what-belongs-here)

## Reading order

**For an author of manifests**, who writes processes and the manifests around them:

1. [The worked example](../examples/packages/sample-reception/README.md) — a whole package read in order, to see how the kinds fit together before reading any rule.
2. [Shared definitions of manifests](manifests/common.md) — the envelope, names, versions and ranges, references, types, expressions, effects, durations, money, secrets and files.
3. [Process](manifests/process.md), then [Skill](manifests/skill.md) and [Agent](manifests/agent.md) — what a process is made of and what its steps call.
4. [Connection](manifests/connection.md), [Trigger](manifests/trigger.md) and [Environment](manifests/environment.md) — where a process runs, what starts it and what it talks to.
5. [Package](manifests/package.md) and [Versions of manifests](versioning.md) — how manifests are bundled, pinned and promoted.
6. [EvalSuite](manifests/eval-suite.md) and [Policy](manifests/policy.md) — how a version is measured and what it must pass.
7. [The expression profile](../profiles/expression-cel.md) and [the type profile](../profiles/json-schema-profile.md), as reference: what an expression may say, and what a type may be.

**For an implementer of an engine**, who builds a library that loads, verifies and runs manifests:

1. [Conventions](conventions.md) — the normative language, the diagnostic format and its codes, and what counts as a breaking change.
2. [Shared definitions of manifests](manifests/common.md) and the chapters of the nine kinds under [Manifests](#manifests) — what an engine reads and the static rules it checks before anything runs.
3. [The type profile](../profiles/json-schema-profile.md) and [the expression profile](../profiles/expression-cel.md) — the types an engine validates and compares, and the expressions it checks and evaluates.
4. [Static validation](validation.md) and [assignability](../profiles/assignability.md) — every rule checked before a run, with its code, and how types are compared on an edge.
5. [Versions of manifests](versioning.md) — digests, immutability, compatibility, the lifecycle and channels.
6. [Semantics](../semantics/README.md): [events](../semantics/events.md), [commands](../semantics/commands.md), [the interpreter](../semantics/interpreter.md) and the [step kinds](#semantics) — what running a process means, rule by rule.
7. [Conformance](../conformance/README.md) — the case format, how a run of the suite is reported, and how conformance is claimed.
8. [Consuming the specification](consuming-the-spec.md) — how an engine pins a release, verifies and unpacks it, and finds the suite in it.
9. [The worked example](../examples/packages/sample-reception/README.md) — a package an engine should load, verify and run.

## Conventions and versions

- [Conventions](conventions.md) — normative language, versioning and breaking changes, the rules for writing schemas, naming in manifests, the diagnostic format and its codes, and how a change travels through the repository.
- [Static validation](validation.md) — normative: the catalogue of static rules `PGV001`–`PGV122` beyond schema validity, how they are applied, and scope introspection.
- [Diagnostics](diagnostics.md) — how diagnostics are used across the specification: the format, the codes by area, the registry, message and fix templates, positions inside expressions.
- [Expressions in manifests](expressions.md) — where expressions appear in each kind, which scopes each position sees, whole values, templates and plain paths, spans and limits.
- [Versions of manifests](versioning.md) — identity by version and digest, the digest rule with worked examples, immutability, compatibility, the lifecycle of a version and channels.
- [Consuming the specification](consuming-the-spec.md) — the release artefact: what it holds, how an engine pins, verifies and unpacks it, where the conformance suite is in it, and how it is built and its digest recorded.

## Manifests

- [Shared definitions of manifests](manifests/common.md) — how a manifest is read; the envelope and metadata; names, versions, version ranges and references to manifests; types; expressions, templates and plain paths; effects; durations; amounts of money; secret references and file references.
- [Skill](manifests/skill.md) — the `Skill` kind: input and output types, effects, connections, the four implementations `code`, `composite`, `prompt` and `remote`, the form in which a model is named, and its static rules.
- [Agent](manifests/agent.md) — the `Agent` kind: model and instructions, input and output types, the allowlist of skills, and the policy of turns, budget, approvals by effect and guardrails, with its static rules.
- [Connection](manifests/connection.md) — the `Connection` kind: a connection type, a configuration and secrets given only by reference; how a package declares a connection type; the built-in type `model-provider`; and its static rules.
- [Process](manifests/process.md) — the `Process` kind: input, output and state types, typed failures, the graph of steps, the scopes of expressions, the step policy (`retry`, `timeout`, `onError`), the ten step kinds and the static rules of a process.
- [Trigger](manifests/trigger.md) — the `Trigger` kind: the target process and channel, the input computed over the scope `trigger`, the eight built-in types, how a package declares a trigger type, and the static rules of a trigger.
- [Environment](manifests/environment.md) — the `Environment` kind: connection bindings, the secret store, channel pointers, allowed and denied effects, payload capture, and the static rules of an environment.
- [Package](manifests/package.md) — the `Package` kind, the descriptor `processgrid.yaml`: the manifests of a package, dependencies and the selection of versions, exports and the resolution of references, extension points, the lockfile `processgrid.lock`, and the static rules of a package.
- [EvalSuite](manifests/eval-suite.md) — the `EvalSuite` kind: target, the dataset and its record format, deterministic and model-judged metrics and the metric contract, the judge connection, budgets of latency and cost, the baseline, the result of a suite, and its static rules.
- [Policy](manifests/policy.md) — the `Policy` kind: the seven gates and their thresholds, promotion into an environment, and the static rules of a policy.

## Semantics

- [Semantics](../semantics/README.md) — what the execution semantics cover, and the identifiers of their rules.
- [Events](../semantics/events.md) — the history of a run: ordering, identifiers, the idempotency key, redaction, typed errors and every event type.
- [Commands](../semantics/commands.md) — how an engine applies commands, delivers invocations and creates child runs, and every command type.
- [The interpreter](../semantics/interpreter.md) — the contract `decide(manifests, history) → commands`, determinism, reactions, the state of a run, and the rules every step shares.
- [`skill`](../semantics/steps/skill.md) — invoking one skill and completing with its output.
- [`agent`](../semantics/steps/agent.md) — running an agent in turns, with its guardrails, approvals and limits.
- [`branch`](../semantics/steps/branch.md) — routing to the first case that holds, or to the default.
- [`map`](../semantics/steps/map.md) — running a body once for each item of a list, within the concurrency.
- [`parallel`](../semantics/steps/parallel.md) — running branches at once and joining them.
- [`subprocess`](../semantics/steps/subprocess.md) — starting a child run, synchronous or detached.
- [`wait`](../semantics/steps/wait.md) — suspending until a duration, a timestamp, a signal or a condition.
- [`human`](../semantics/steps/human.md) — a task for people, its due time, its timeout and what happens then.
- [`set`](../semantics/steps/set.md) — changing the state of the run by expressions.
- [`end`](../semantics/steps/end.md) — finishing a scope with an output or a typed failure.
- [Trigger dispatch](../semantics/host/triggers.md) — the rules of a host: when a trigger fires and what run it starts.
- [Version lifecycle and promotion](../semantics/host/lifecycle.md) — the rules of a host: applying versions, their transitions, gate results, promotion to channels and rollback.
- [Requests](../semantics/host/requests.md) — the rules of a host: how a request to the control API is read where the contract leaves a choice, and which error answers a request that breaks two rules.
- [Evaluation](../semantics/host/evaluation.md) — the rules of a host: running an evaluation suite, scoring by metrics and judges, exact aggregation, thresholds, budgets, the baseline, the verdict and the score record.
- [Canaries and shadow runs](../semantics/host/rollouts.md) — the rules of a host: the canary and the shadow of a channel, assigning runs to a canary by their identifiers, analysing a canary window by window, promotion and abort, and shadow runs whose effects are suppressed.
- [Drift](../semantics/host/drift.md) — the rules of a host: watching the versions a channel points to on their live runs, the release baseline, windows and gaps, when a fall in a score breaches the drift gate's `maxDrift`, and the event `drift.breached` that a `state` trigger can react to.

## Profiles

- [Profiles](../profiles/README.md) — what a profile is and which ones the specification has.
- [The type profile](../profiles/json-schema-profile.md) — the subset of JSON Schema 2020-12 in which every type is written, its portable regular expressions, and assignability.
- [The expression profile](../profiles/expression-cel.md) — the restricted CEL of expressions: grammar, types, scopes, functions, evaluation and diagnostics.
- [Assignability](../profiles/assignability.md) — normative: the algorithm that decides whether one type is assignable to another, its conservative cases and its limits.
- [Normalisation of derived schemas](../profiles/normalisation.md) — normative: how an engine rewrites a schema that a library derives from a native type into a profile schema, and what it rejects, with the code and the fix for each rejection.
- [`json-schema-profile.schema.json`](../profiles/json-schema-profile.schema.json) — the meta-schema of the type profile.

## Conformance

- [Conformance](../conformance/README.md) — the format of a case, the types `validation`, `expression` and `decide`, running the suite and claiming conformance.
- [`case.schema.json`](../conformance/case.schema.json) — the schema of a conformance case.
- [`result.schema.json`](../conformance/result.schema.json) — the schema of the result file of a run of the suite.
- [`COVERAGE.md`](../conformance/COVERAGE.md) — which codes and which rules of the semantics the cases cover, and which validation cases the checker of this repository executes (generated).

## The control API

- [The control API](../api/README.md) — normative: the contract a host of an engine exposes over HTTP, its operations, errors as diagnostics, the request document, authentication, idempotency, pagination and the order of lists, and the codes `PGA001`–`PGA012`.
- [`control-api.openapi.yaml`](../api/control-api.openapi.yaml) — the contract as an OpenAPI 3.1.1 document.

## Schemas

[`schemas/`](../schemas/README.md) holds the schemas of the manifest kinds; [`schemas/common/`](../schemas/common/README.md) the definitions they share. [`index.json`](../schemas/index.json) maps the name of each example directory to its schema.

The kinds:

- [`skill.schema.json`](../schemas/skill.schema.json) — a `Skill`.
- [`agent.schema.json`](../schemas/agent.schema.json) — an `Agent`.
- [`process.schema.json`](../schemas/process.schema.json) — a `Process`, with the definitions its steps share.
- [`trigger.schema.json`](../schemas/trigger.schema.json) — a `Trigger`, a union of its eight types.
- [`connection.schema.json`](../schemas/connection.schema.json) — a `Connection`.
- [`environment.schema.json`](../schemas/environment.schema.json) — an `Environment`.
- [`package.schema.json`](../schemas/package.schema.json) — the descriptor of a package.
- [`lockfile.schema.json`](../schemas/lockfile.schema.json) — the lockfile of a package.
- [`eval-suite.schema.json`](../schemas/eval-suite.schema.json) — an `EvalSuite`.
- [`evals/record.schema.json`](../schemas/evals/record.schema.json) — a record of the dataset of a suite.
- [`evals/observation.schema.json`](../schemas/evals/observation.schema.json) — what was observed when the target of a suite ran for one case.
- [`evals/metric-input.schema.json`](../schemas/evals/metric-input.schema.json) — the input of the skill of a metric.
- [`evals/score-record.schema.json`](../schemas/evals/score-record.schema.json) — what a host keeps of one run of a suite: scores, verdicts and measurements.
- [`policy.schema.json`](../schemas/policy.schema.json) — a `Policy`.

The step kinds, in [`schemas/steps/`](../schemas/steps/):

- [`skill.schema.json`](../schemas/steps/skill.schema.json) — a `skill` step.
- [`agent.schema.json`](../schemas/steps/agent.schema.json) — an `agent` step.
- [`branch.schema.json`](../schemas/steps/branch.schema.json) — a `branch` step.
- [`map.schema.json`](../schemas/steps/map.schema.json) — a `map` step.
- [`parallel.schema.json`](../schemas/steps/parallel.schema.json) — a `parallel` step.
- [`subprocess.schema.json`](../schemas/steps/subprocess.schema.json) — a `subprocess` step.
- [`wait.schema.json`](../schemas/steps/wait.schema.json) — a `wait` step.
- [`human.schema.json`](../schemas/steps/human.schema.json) — a `human` step.
- [`set.schema.json`](../schemas/steps/set.schema.json) — a `set` step.
- [`end.schema.json`](../schemas/steps/end.schema.json) — an `end` step.

The trigger types, in [`schemas/triggers/`](../schemas/triggers/):

- [`api.schema.json`](../schemas/triggers/api.schema.json) — an `api` trigger.
- [`webhook.schema.json`](../schemas/triggers/webhook.schema.json) — a `webhook` trigger.
- [`schedule.schema.json`](../schemas/triggers/schedule.schema.json) — a `schedule` trigger.
- [`event.schema.json`](../schemas/triggers/event.schema.json) — an `event` trigger.
- [`condition.schema.json`](../schemas/triggers/condition.schema.json) — a `condition` trigger.
- [`state.schema.json`](../schemas/triggers/state.schema.json) — a `state` trigger.
- [`channel.schema.json`](../schemas/triggers/channel.schema.json) — a `channel` trigger, of a type a package declares.
- [`manual.schema.json`](../schemas/triggers/manual.schema.json) — a `manual` trigger.

The semantics, in [`schemas/semantics/`](../schemas/semantics/):

- [`event.schema.json`](../schemas/semantics/event.schema.json) — an event of the history of a run.
- [`command.schema.json`](../schemas/semantics/command.schema.json) — a command of the interpreter.
- [`host-event.schema.json`](../schemas/semantics/host-event.schema.json) — an event a host records about a version in an environment, outside the history of a run: `drift.breached`.

The shared definitions, in [`schemas/common/`](../schemas/common/README.md):

- [`envelope.schema.json`](../schemas/common/envelope.schema.json) — the four members of every manifest.
- [`metadata.schema.json`](../schemas/common/metadata.schema.json) — the metadata of a kind that is not versioned.
- [`versioned-metadata.schema.json`](../schemas/common/versioned-metadata.schema.json) — the metadata of a versioned kind.
- [`name.schema.json`](../schemas/common/name.schema.json) — a name.
- [`version.schema.json`](../schemas/common/version.schema.json) — a semantic version.
- [`version-range.schema.json`](../schemas/common/version-range.schema.json) — a version range.
- [`manifest-reference.schema.json`](../schemas/common/manifest-reference.schema.json) — a reference `name@range`.
- [`type-reference.schema.json`](../schemas/common/type-reference.schema.json) — a type position, by the meta-schema of the type profile.
- [`expression.schema.json`](../schemas/common/expression.schema.json) — the shape of a whole-value expression.
- [`template.schema.json`](../schemas/common/template.schema.json) — the shape of a template.
- [`plain-path.schema.json`](../schemas/common/plain-path.schema.json) — the shape of a plain path.
- [`effect.schema.json`](../schemas/common/effect.schema.json) — the name of an effect.
- [`effect-declarations.schema.json`](../schemas/common/effect-declarations.schema.json) — the effects a package declares.
- [`effects.json`](../schemas/common/effects.json) — the core effects, as declarations.
- [`duration.schema.json`](../schemas/common/duration.schema.json) — a duration.
- [`canary.schema.json`](../schemas/common/canary.schema.json) — the canary of a channel: a version and the percentage of runs it takes.
- [`money.schema.json`](../schemas/common/money.schema.json) — an amount of money.
- [`exact-score.schema.json`](../schemas/common/exact-score.schema.json) — a score from 0 to 1 written exactly, as a decimal or a fraction in lowest terms.
- [`latency-budget.schema.json`](../schemas/common/latency-budget.schema.json) — the longest latencies allowed at percentiles.
- [`secret-reference.schema.json`](../schemas/common/secret-reference.schema.json) — a secret named and never written.
- [`file-reference.schema.json`](../schemas/common/file-reference.schema.json) — a file of the package.
- [`model.schema.json`](../schemas/common/model.schema.json) — the model a prompt skill or an agent calls.
- [`connection-type.schema.json`](../schemas/common/connection-type.schema.json) — the name of a connection type.
- [`connection-type-declarations.schema.json`](../schemas/common/connection-type-declarations.schema.json) — the connection types a package declares.
- [`connection-types.json`](../schemas/common/connection-types.json) — the built-in connection types, as declarations.
- [`model-provider-configuration.schema.json`](../schemas/common/model-provider-configuration.schema.json) — the configuration of a `model-provider` connection.
- [`trigger-type-declarations.schema.json`](../schemas/common/trigger-type-declarations.schema.json) — the trigger types a package declares.
- [`run.schema.json`](../schemas/common/run.schema.json) — the identifiers and values that events and commands share.
- [`diagnostic.schema.json`](../schemas/common/diagnostic.schema.json) — a diagnostic.
- [`schema-diagnostics.json`](../schemas/common/schema-diagnostics.json) — the codes of the area `S`, by the keyword that was violated.
- [`diagnostic-codes.json`](../schemas/common/diagnostic-codes.json) — the registry of every diagnostic code of the specification, with its title, severity and defining chapter.
- [`diagnostic-codes.schema.json`](../schemas/common/diagnostic-codes.schema.json) — the schema of that registry.

## The worked example

- [`sample-reception`](../examples/packages/sample-reception/README.md) — a complete package with manifests of all nine kinds: a process with a classifying agent, a branch on its output, a human approval with a timeout, an answering agent and eight of the ten step kinds; skills with `code` and `prompt` implementations; connections, a trigger, an environment, an evaluation suite with its dataset, a policy, and a lockfile with a real digest of the package it depends on, [`lab-records`](../examples/packages/lab-records/README.md).
- [Examples](../examples/README.md) — valid and invalid examples of every schema.

## What belongs here

- **Conventions** — how the repository is written: naming, the style of schemas and descriptions, diagnostic codes, versioning, the use of the BCP 14 key words.
- **Explanatory chapters** — the concepts behind the specification, the reasons for its design, and guided walks through its parts. There are none yet.
- A glossary.
- This index, which links every chapter and every schema.

## What does not belong here

- Requirements on manifests or engines outside the chapters on manifests and the diagnostic format that the conventions define. They belong in [`schemas/`](../schemas/README.md), [`profiles/`](../profiles/README.md) and [`semantics/`](../semantics/README.md).
- Proposals for change. They belong in [`rfcs/`](../rfcs/README.md).
- Documentation of a particular engine. Each engine documents itself.
