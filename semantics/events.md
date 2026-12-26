# Events

A run is event-sourced. Everything an engine knows about a run is in its **history**: the list of events the engine has recorded for it, oldest first. The state of the run at any moment is a fold over that list, and nothing else; the [interpreter](interpreter.md) reads the history and nothing about the run besides it. This chapter defines the history, the identifiers its events use, the idempotency key, what is redacted, the typed error, and every event type with its members. The schema of an event is [`schemas/semantics/event.schema.json`](../schemas/semantics/event.schema.json), and the values that events and commands share are in [`schemas/common/run.schema.json`](../schemas/common/run.schema.json); the commands that produce most events are in [commands.md](commands.md).

The chapter is normative. The key words MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT, SHOULD, SHOULD NOT, RECOMMENDED, NOT RECOMMENDED, MAY and OPTIONAL are to be interpreted as described in BCP 14 ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) when, and only when, they appear in all capitals. Each requirement has an identifier, such as `E-HIST-2`, that a conformance case cites; the scheme is described in [the README of this directory](README.md#rule-identifiers).

The examples come from a laboratory that receives, weighs and analyses samples: a process `sample-analysis` with steps such as `weigh`, `classify`, `measureAliquots`, `checks` and `review`.

## Contents

- [The history](#the-history)
- [Ordering](#ordering)
- [Identifiers](#identifiers)
- [The idempotency key](#the-idempotency-key)
- [Payloads, secrets and redaction](#payloads-secrets-and-redaction)
- [Errors](#errors)
- [Events by step kind](#events-by-step-kind)
- [Lifecycle events of state triggers](#lifecycle-events-of-state-triggers)
- [Shared values](#shared-values)
- [The events at a glance](#the-events-at-a-glance)
- [Catalogue of events](#catalogue-of-events)

## The history

An event is a JSON object. Every event has a `type`, which selects its kind, a `sequence`, its position in the history, and a `time`, when the engine recorded it. An event that a command produced also has a `cause` ([commands.md](commands.md#what-a-command-is)), and an event in which payload capture reduced payload values has `redacted` ([Payloads, secrets and redaction](#payloads-secrets-and-redaction)). Its other members are fixed by its type, in the [catalogue](#catalogue-of-events).

Events come from two sources. Most are produced by **commands**: the interpreter decides on a command, and the engine applies it by doing what it asks and recording its event. The others are **external**: they record a fact that the interpreter cannot decide, such as an executor's result, the passing of time or a person's answer.

**E-HIST-1.** Every event of a history MUST be valid against [`event.schema.json`](../schemas/semantics/event.schema.json).

**E-HIST-2.** The first event of a history MUST be `run.started`, with `sequence` 1. A history MUST NOT contain a second `run.started`.

**E-HIST-3.** A history is append-only. An engine MUST NOT change, reorder or remove an event it has appended, with one exception: the reduction of payload values that [E-RED-2](#payloads-secrets-and-redaction) requires.

**E-HIST-4.** `run.completed`, `run.failed` and `run.cancelled` are the **final** events. A history MUST contain at most one of them, and an engine MUST NOT append any event after it. A result that arrives for a run that has ended is not recorded.

**E-HIST-5.** An event that a command produced MUST carry the `cause` of that command. An external event MUST NOT carry `cause`.

**E-HIST-6.** Only these types are external, and an engine MUST NOT record an event of any other type except by applying a command:

| External event | Recorded when |
| --- | --- |
| `run.started` | The engine creates the run ([I-RUN-1](interpreter.md#run-start)). |
| `run.cancel-requested` | Someone asks for the run to be cancelled, or its parent run asks for it with `cancel-subprocess`. |
| `step.started` | An executor begins an attempt of a skill step. |
| `step.completed`, `step.failed` | An executor reports the result of an attempt of a skill step. |
| `timer.fired` | A timer becomes due. |
| `signal.received` | A signal is sent to the run. |
| `human-task.claimed`, `human-task.delegated`, `human-task.answered` | A person acts on a task. |
| `agent.model-call-completed`, `agent.model-call-failed` | A model call returns. |
| `agent.tool-call-completed`, `agent.tool-call-failed` | An executor reports the result of a tool call. |
| `agent.guardrail-completed`, `agent.guardrail-failed` | An executor reports the result of a guardrail. |
| `agent.approval-granted`, `agent.approval-denied` | A person decides on an approval. |
| `subprocess.completed`, `subprocess.failed` | The child run of a synchronous subprocess step ends, or cannot be created. |

`step.completed`, `step.failed` and `agent.tool-call-failed` are also recorded by commands (for example a step whose input cannot be evaluated, or a tool call the agent may not make); an event of these types carries `cause` exactly when a command recorded it.

**E-HIST-7.** An external event MUST be about something the history asked for and that is still outstanding, and a result MUST be recorded at most once:

| External event | Only for |
| --- | --- |
| `step.started` | An attempt whose `step.scheduled` has `invocation` and that has no result from an executor yet. It MAY be recorded more than once for one attempt, when the engine delivers the invocation again. |
| `step.completed`, `step.failed` from an executor | An attempt whose `step.scheduled` has `invocation` and that has no result from an executor yet: one result per attempt. |
| `timer.fired` | A timer that was started, by `timer.started` or `step.retry-scheduled`, and has neither fired nor been cancelled. |
| `human-task.claimed`, `human-task.delegated`, `human-task.answered` | An **open** task: created, and not answered, timed out or cancelled. Who may act is in E-HIST-9. |
| `agent.model-call-completed`, `agent.model-call-failed` | A model call, identified by its activation, turn and attempt, that was requested and has no result yet. |
| `agent.tool-call-completed`, `agent.tool-call-failed` | A tool call, identified by its activation, turn and index, that was requested with `agent.tool-call-requested` and has no result yet. |
| `agent.guardrail-completed`, `agent.guardrail-failed` | A guardrail that was requested with `agent.guardrail-requested` and has no result yet. |
| `agent.approval-granted`, `agent.approval-denied` | An approval that was requested and not yet decided. |
| `subprocess.completed`, `subprocess.failed` | A synchronous subprocess attempt that was started and has no result yet. |

The interpreter decides which of these events still matter; one that arrives after its attempt was given up, such as a result after a timeout, is recorded and has no effect ([I-STATE-4](interpreter.md#the-state-of-a-run)).

**E-HIST-8.** An engine MUST check the content of these external events before it records them:

- The `output` of a `step.completed` from an executor MUST be valid against the output type of the pinned skill. When it is not, the engine MUST record `step.failed` with the error type `output-invalid` instead.
- The `output` of an `agent.tool-call-completed` MUST be valid against the output type of the pinned skill. When it is not, the engine MUST record `agent.tool-call-failed` with `output-invalid` instead.
- An `agent.model-call-completed` MUST have exactly one of `output` and `toolCalls`.
- The `verdict` of an `agent.guardrail-completed` MUST be valid against the verdict type of a guardrail ([Guardrails](../docs/manifests/agent.md#guardrails)). When it is not, the engine MUST record `agent.guardrail-failed` with `output-invalid` instead.
- The `answer` of a `human-task.answered` MUST be valid against the form type of the human step. An answer that is not is refused to the person who gave it and not recorded.

**E-HIST-9.** The **assignees** of a task are the principals of its `human-task.created`, or of its latest `human-task.escalated`. A person is an assignee when a principal `user:<id>` names them or a principal `group:<id>` names a group they belong to; an answer by a member of a group counts as an answer by the group. The **claimant** is the principal of the latest `human-task.claimed` or the `to` of the latest `human-task.delegated`, whichever is later, and there is none after a `human-task.escalated`. An engine MUST record:

- `human-task.claimed` only by an assignee, for a task without a claimant;
- `human-task.delegated` only by the claimant, and only to a `user:` principal;
- `human-task.answered` only by the claimant, or by an assignee of a task without a claimant.

**E-HIST-10.** The `time` of an event SHOULD NOT be earlier than the `time` of the event before it. The interpreter never reads it ([I-DECIDE-3](interpreter.md#the-contract)).

## Ordering

**E-ORD-1.** The `sequence` of the first event is 1 and the `sequence` of every later event MUST be one more than that of the event before it. A history has no gaps and no two events with one number.

**E-ORD-2.** After an engine appends an external event, it MUST call the interpreter on the history and apply the commands it returns ([C-APPLY-1](commands.md#applying-commands)) before it appends any other event. External events that arrive meanwhile wait.

A history is therefore a series of segments, each an external event followed by the events of the commands the interpreter decided in reaction to it. The order of the external events is the order in which the engine observed the facts they record; when two facts happen at once, the order in which the engine appends them decides, and the history is the record of that decision. Every later reading of the history — by the interpreter, after a restart, on another engine — sees the same order and comes to the same state.

## Identifiers

**E-ID-1. Runs.** The engine gives a run that a trigger or a person started an identifier of its choice: letters, digits, `.`, `_` and `-`, beginning with a letter or a digit. It MUST be unique among the runs of the engine and MUST NOT contain `~`.

**E-ID-2. Child runs.** A run that a subprocess step starts is a **child run**. Its identifier is the identifier of its parent, `~`, and the number of `subprocess.started` events in the history of the parent up to and including the one that records it: the first child of `run-5b2e9c` is `run-5b2e9c~1`, the first child of that child `run-5b2e9c~1~1`. The interpreter computes it, so that the parent records it without asking the engine.

An identifier of a run is at most 128 characters long. A child run that would get a longer identifier is never started: the subprocess step fails instead, as [I-SUB-1](steps/subprocess.md) says.

**E-ID-3. Scope instances.** A **scope instance** is one execution of a graph of steps: the graph of the process, once per run; the sub-graph of a map step, once per item of one of its activations; the sub-graph of a branch of a parallel step, once per activation of that step. Each step belongs to the graph that declares it, and is entered only in scope instances of that graph.

**E-ID-4. Activations.** Each entry of a step in a scope instance is an **activation**, the unit that events about steps are about. An activation is identified by a string:

```abnf
activation = *( frame scope "/" ) frame
frame      = step-id "#" visit
scope      = "[" index "]" / "." branch-name   ; an item of a map, a branch of a parallel step
step-id    = %x61-7A *( ALPHA / DIGIT )         ; the identifier of the step in its graph
visit      = %x31-39 *DIGIT                      ; 1, 2, …
index      = "0" / %x31-39 *DIGIT                ; 0, 1, …
```

`branch-name` has the form of `step-id`. The frames before the last one name the activations of the enclosing map and parallel steps, outermost first, each followed by the item or branch the activation lies in; the last frame names the step itself. The **visit** is one more than the number of earlier activations of the same step in the same scope instance: a step entered a second time, through a loop, has the visit 2.

| Activation | Means |
| --- | --- |
| `weigh#1` | The first activation of the step `weigh` of the process. |
| `review#2` | The second activation of `review`, after a loop led back to it. |
| `measureAliquots#1[2]/titrate#1` | The step `titrate` in the item with index 2 of the first activation of the map step `measureAliquots`. |
| `checks#1.microbiology/culture#1` | The step `culture` in the branch `microbiology` of the first activation of the parallel step `checks`. |

**E-ID-5. Attempts.** The attempts of an activation are numbered from 1; a retry makes the next attempt. The attempts of one model call of an agent step are numbered from 1 as well.

**E-ID-6. Calls of an agent.** A **turn** of an agent step is one model call and the tool calls its response asks for; turns are numbered from 1. The tool calls of a turn are numbered by their position in the response, from 0. A guardrail is numbered by its position among the guardrails of the policy with the same `check`, from 0. A model call is named `model-<turn>`, a tool call `tool-<turn>.<index>` and the call of a guardrail `guardrail-<check>-<index>`: `model-2`, `tool-2.0`, `guardrail-input-0`.

**E-ID-7. Timers.** A timer belongs to an activation and has a purpose. Its identifier is:

```abnf
timer   = activation [ "/model-" turn ] "/" purpose
purpose = "timeout" / "retry-" attempt / "wait" / "due" / "deadline-" level
level   = "0" / "1"
```

| Purpose | Timer |
| --- | --- |
| `timeout` | The timeout of the step, across all its attempts. |
| `retry-<n>` | The delay before attempt *n*. With `/model-<turn>`, the delay before attempt *n* of that model call. |
| `wait` | The length of time or the instant a wait step waits for. |
| `due` | The due time of a human task, after which it is overdue. |
| `deadline-<level>` | The timeout of a human task: level 0 for the first, level 1 for the timeout after its escalation. |

`turn` and `attempt` are written as numbers without leading zeros. Every timer an activation can start has a different identifier, so the identifier alone says which timer fired.

**E-ID-8. Tasks.** A human step has at most one task per activation, and the task is identified by the activation.

**E-ID-9. Principals.** A person is written `user:<id>` and a group of people `group:<id>`, with an identifier as a human step writes its assignees ([`human`](../docs/manifests/process.md#human)): it begins with a letter or a digit and consists of letters, digits, `.`, `_`, `@`, `+` and `-`. A principal, `user:` or `group:` included, is at most 255 characters long; a longer string is not a principal.

**E-ID-10. Lengths.** An identifier is counted in characters, and has a bound:

| Identifier | At most |
| --- | --- |
| A run ([E-ID-1](#identifiers), [E-ID-2](#identifiers)) | 128 |
| An activation (E-ID-4) | 1024 |
| A timer (E-ID-7) | 1100 |
| An idempotency key ([E-KEY-1](#the-idempotency-key)) | 1300 |

These are the bounds of [`runId`, `activation`, `timerId` and `idempotencyKey`](#shared-values) in the schemas. An activation grows with the nesting of map and parallel steps, the lengths of the identifiers of their steps and branches, and the digits of visits and item indexes; a timer and a key add a suffix to an activation, and a key a run identifier before it. The bounds of timers and keys leave room for the longest run identifier and for every suffix with the counters at their first values — turn 1, the first retry, index 0, such as `/model-1/retry-2` or `/guardrail-output-0` — beyond an activation of 1024 characters. [PGV118](../docs/validation.md#pgv118) rejects a process in which the first visit of a step already needs an identifier beyond its bound. A later visit, an item of a higher index or a later turn can still need a longer identifier while the run executes: the interpreter then fails the run with `limit-exceeded` instead of emitting the command ([I-REACT-6](interpreter.md#reactions)), and a child run whose identifier would be too long fails its subprocess step (E-ID-2).

## The idempotency key

Steps execute at least once: an engine that loses track of an invocation, because it restarted or because an executor did not answer, delivers it again. The **idempotency key** lets the skill recognise a delivery it has already acted on.

**E-KEY-1.** The idempotency key is a function of the run, the activation and, inside an agent step, the call:

| Invocation | Key | Example |
| --- | --- | --- |
| An attempt of a skill step | *run* `/` *activation* | `run-5b2e9c/weigh#1` |
| A model call of an agent step | *run* `/` *activation* `/model-` *turn* | `run-5b2e9c/classify#1/model-2` |
| A tool call of an agent step | *run* `/` *activation* `/tool-` *turn* `.` *index* | `run-5b2e9c/classify#1/tool-2.0` |
| The call of a guardrail of an agent step | *run* `/` *activation* `/guardrail-` *check* `-` *index* | `run-5b2e9c/classify#1/guardrail-output-0` |

*run* is the identifier of the run ([E-ID-1](#identifiers), [E-ID-2](#identifiers)), *activation* the identifier of the activation ([E-ID-4](#identifiers)) and *turn*, *check* and *index* those of the call ([E-ID-6](#identifiers)). Because an activation identifier contains the identifiers of the enclosing activations with their map items and parallel branches, and because a run identifier contains no `/`, two different invocations never have the same key, and one invocation has the same key on every engine and after every restart.

**E-KEY-2.** The key does not contain the attempt. Every attempt of an invocation has the same key, and the attempt number is delivered beside it. A retry follows a failure whose effect is unknown — an attempt that timed out may have done its work — so the retry must be recognisable as the same operation; a skill that wants to tell attempts apart combines the key with the attempt.

**E-KEY-3.** With every delivery of an invocation, the first and every later one, an engine MUST give the skill implementation the idempotency key and the attempt number. A skill whose effects are not idempotent SHOULD use the key to make sure that its effect happens at most once.

**E-KEY-4.** An attempt of a subprocess step has no key. An engine MUST create at most one child run for each attempt of a subprocess step, and the identifier of the child run ([E-ID-2](#identifiers)) identifies it.

## Payloads, secrets and redaction

A **payload member** is a member of an event that holds data of the run rather than data about it: an input or an output, the state, the items of a map, a signal's data, an answer, a model's response, the arguments and output of a tool call, the payload of an error, the value a guardrail checks and its verdict, and the context of a trigger. The [catalogue](#catalogue-of-events) marks every payload member with "Payload"; `error.payload` and `trigger.context` are payload members wherever an error or a trigger appears.

**E-RED-1. Secrets.** The value of a secret never enters a history ([secret references](../docs/manifests/common.md#secret-references)). Events and commands carry the names of secrets, never their values: the interpreter never sees a secret value, and the engine resolves a secret only when it delivers an invocation. When the result of an executor, the response of a model or the data of a signal contains, inside a string, the value of a secret that the engine resolved for the run, the engine MUST replace each occurrence with `[secret:<name>]`, where `<name>` is the name of the secret, before it records the event.

**E-RED-2. Payload capture.** The environment in which the run executes gives each payload value a **capture mode**, by its [`payloadCapture`](../docs/manifests/environment.md#payload-capture): `full`, `digest` or `none`. The **payload values** of an event are the values of its payload members, with two refinements where the schema of the event fixes the shape of a member: each item of the `items` of `map.started` is a payload value, and so is the `arguments` of each tool call in the `toolCalls` of `agent.model-call-completed`. `error.payload` and `trigger.context` are payload values wherever an error or a trigger appears. The mode of a payload value is the mode that `payloadCapture` gives to `inputs` or to `outputs`, as this table says:

| Mode of | Payload values |
| --- | --- |
| `inputs` | `input` of `run.started` and of `step.scheduled`; `trigger.context`; each item of `items` of `map.started`; `arguments` of `agent.tool-call-requested` and `agent.approval-requested`; `value` of `agent.guardrail-requested` |
| `outputs` | `output` of `run.completed`, `step.completed`, `agent.model-call-completed`, `agent.tool-call-completed` and `subprocess.completed`; `state` of `step.completed`; `payload` of `signal.received`; `answer` of `human-task.answered`; the `arguments` of each tool call in `toolCalls`; `verdict` of `agent.guardrail-completed`; every `error.payload` |

A payload value in the mode `full` stays in the history as long as the history is kept. For a payload value in the mode `digest` or `none`, an engine:

- MUST keep the value available to the interpreter until the run has ended;
- MUST NOT expose the value beyond the interpreter: a copy of the history that leaves the engine's store — through an interface, an export, a log or a trace — carries the value reduced (E-RED-3);
- MUST reduce the value in the history it keeps once the run has ended.

**E-RED-3. Reduced values.** To **reduce** a payload value, an engine replaces it with `null` in its place and adds to the `redacted` of the event a member whose key is the JSON pointer ([RFC 6901](https://www.rfc-editor.org/rfc/rfc6901)) of the value within the event and whose value is the **redaction record** of the mode:

| Mode | Redaction record |
| --- | --- |
| `digest` | `{"capture": "digest", "digest": <d>, "length": <n>}`, where *d* is the [digest of the JSON value](../docs/versioning.md#the-hash) and *n* the number of bytes of its [canonical JSON](../docs/versioning.md#canonical-json) |
| `none` | `{"capture": "none"}` |

The digest and the length are those of the value as it was recorded, after the replacement of secrets ([E-RED-1](#payloads-secrets-and-redaction)). A reduced value keeps its place: a member stays a member, with the value `null`, and an item stays an item, so that every member the schema of the event requires is still present and the other items keep their indexes. A payload member that is absent from the event has no value to reduce. An event in which no value was reduced has no `redacted`, and the `redacted` of an event names only values that were reduced in it. For example, a `run.started` whose input was reduced in the mode `digest` and whose trigger context in the mode `none`, and a `step.failed` whose error payload, a value inside the member `error`, was reduced in the mode `digest`:

```yaml
type: run.started
sequence: 1
time: "2026-03-02T09:15:00Z"
redacted:
  /input: {capture: digest, digest: "sha256:d1f1ae8b57c9ac34358dac93f07270e7c666fa804847e47f0b0f0037cd89ee9a", length: 39}
  /trigger/context: {capture: none}
runId: run-5b2e9c
process: {name: sample-analysis, version: "1.4.0", digest: "sha256:3f1c9a7e52b04d6688e1f0a2c4b6d8e0a1c3e5f7092b4d6f8a0c2e4f6a8b0c2d"}
input: null
pins: []
environment: staging
trigger: {name: sample-registered, type: event, context: null}
```

```yaml
type: step.failed
sequence: 12
time: "2026-03-02T09:15:04Z"
redacted:
  /error/payload: {capture: digest, digest: "sha256:14c7fbba14398891b4d723eb78c6dbb9821c51f4dbb924cf211a034f07e5f163", length: 55}
activation: "weigh#1"
attempt: 1
error:
  type: unavailable
  message: The bench balance did not answer.
  payload: null
```

The input was `{"sampleId": "S-004211", "matrix": "soil"}`, whose canonical JSON `{"matrix":"soil","sampleId":"S-004211"}` has 39 bytes; the error payload was `{"balance": "bench-2", "lastSeen": "2026-03-02T09:14:58Z"}`.

**E-RED-4.** The history that an engine gives the interpreter for a run that has not ended MUST have every payload value as it was recorded: no event of it has `redacted`.

**E-RED-5. Validating a history.** A history is valid against [`event.schema.json`](../schemas/semantics/event.schema.json) ([E-HIST-1](#the-history)) in every copy of it: the **live** history that the interpreter reads, which has every payload value and no `redacted` (E-RED-4), and every **retained** or exported copy, in which the values that payload capture reduced are `null`. The schema of every payload value admits `null`. A statement of the [catalogue](#catalogue-of-events) that a payload is valid against a type of a manifest — the input type of the process, the form type of a step — holds for the value as it was recorded and is not checked against a reduced value.

## Errors

A failure is described by a **typed error**: an object with a `type`, which a process can route on, an optional `message` for people and an optional `payload`, of the payload type of the error type. Its schema is [`error`](#shared-values). It is the value that a step reached through `onError` reads as `steps.<id>.error` ([I-STATE-8](interpreter.md#the-state-of-a-run)), and its members correspond to those of a typed failure in a manifest: the `error` of a failure is the `type` of the error ([Typed failures](../docs/manifests/process.md#typed-failures)).

**E-ERR-1.** The `type` of an error is an error type as the process chapter defines it: a kebab-case name, optionally preceded by the name of a package and `/`. The specification defines the **core error types** below; this table is the one list of them. A process, a skill, an agent or a package MAY define error types of other names, and MUST NOT define one of these names.

| Type | Meaning |
| --- | --- |
| `timeout` | A step did not end within its timeout ([I-TIMEOUT-1](interpreter.md#timeouts)), or a human task was not answered within its last timeout. |
| `cancelled` | The child run of a subprocess step was cancelled. |
| `unavailable` | The executor, the model provider or another system that an invocation needs could not be reached; the same request may succeed later. |
| `execution-failed` | An executor reported a failure without a more specific type, or the interpreter could not start an invocation. |
| `expression-error` | Evaluating an expression of the step failed with an evaluation error of the [expression profile](../profiles/expression-cel.md#evaluation); `payload.code` is its code. |
| `input-invalid` | The input of an invocation, as evaluated, is not valid against the input type it is given to. |
| `output-invalid` | An output is not valid against the output type it must have. |
| `state-invalid` | A state that a set step or `initialState` computed is not valid against the state type of the process. |
| `tool-not-allowed` | A model asked for a tool that the agent may not call. It is given to the model as the result of the call. |
| `approval-denied` | A person refused a call that needed an approval. For a tool call it is given to the model as the result of the call; for a guardrail it fails the agent step. |
| `max-turns-exceeded` | An agent needed another turn after `policy.maxTurns` turns. |
| `budget-exceeded` | An agent would need another model call after its cost or its tokens reached the limit of `policy.budget`. |
| `guardrail-failed` | A guardrail of an agent returned a verdict that does not pass; `payload.guardrail` is its `check` and `index`, and `payload.reason` the reason of the verdict when it has one. |
| `loop-limit-exceeded` | A loop of steps that do not wait for anything was entered more often than the interpreter allows ([I-REACT-5](interpreter.md#reactions)). |
| `effect-suppressed` | A shadow run did not make a call that has a suppressed effect or asks a person, and did not create a task ([H-ROLL-12](host/rollouts.md#suppressed-effects)); `payload.effects` lists the effects that were suppressed. |
| `limit-exceeded` | An identifier that the run needs — an activation, a timer identifier or an idempotency key — would be longer than its bound ([E-ID-10](#identifiers), [I-REACT-6](interpreter.md#reactions)). |

Which failures are retried is decided by the step's `retry` ([I-RETRY-2](interpreter.md#retry)), not by the error type.

## Events by step kind

After the `step.scheduled` of the first attempt of an activation, these are the events about that activation that can follow it, until it ends. Events about the activations inside a map item or a parallel branch are about those activations. Besides these, at any time, `run.cancel-requested` can arrive, and the run can end with `run.cancelled` or `run.failed`, which ends every activation ([I-CANCEL-2](interpreter.md#cancellation)).

| Kind | Events that can follow the scheduling of an activation | Rules |
| --- | --- | --- |
| `skill` | `timer.started` (timeout), `step.started`, `step.completed`, `step.failed`, `timer.fired`, `timer.cancelled`, `step.retry-scheduled`, `step.scheduled` (next attempt), `step.cancelled` | [skill.md](steps/skill.md) |
| `agent` | `timer.started`, `agent.guardrail-requested`, `agent.guardrail-completed`, `agent.guardrail-failed`, `agent.model-call-requested`, `agent.model-call-completed`, `agent.model-call-failed`, `step.retry-scheduled` (of a model call), `agent.tool-call-requested`, `agent.tool-call-completed`, `agent.tool-call-failed`, `agent.approval-requested`, `agent.approval-granted`, `agent.approval-denied`, `timer.fired`, `timer.cancelled`, `step.completed`, `step.failed`, `step.cancelled` | [agent.md](steps/agent.md) |
| `branch` | `step.completed`, `step.failed` | [branch.md](steps/branch.md) |
| `map` | `timer.started`, `map.started`, the events of the activations in its items, `map.joined`, `timer.fired`, `timer.cancelled`, `step.completed`, `step.failed`, `step.cancelled` | [map.md](steps/map.md) |
| `parallel` | `timer.started`, `parallel.started`, the events of the activations in its branches, `parallel.joined`, `timer.fired`, `timer.cancelled`, `step.completed`, `step.failed`, `step.cancelled` | [parallel.md](steps/parallel.md) |
| `subprocess` | `timer.started`, `subprocess.started`, `subprocess.completed`, `subprocess.failed`, `subprocess.cancel-requested`, `timer.fired`, `timer.cancelled`, `step.retry-scheduled`, `step.scheduled` (next attempt), `step.completed`, `step.failed`, `step.cancelled` | [subprocess.md](steps/subprocess.md) |
| `wait` | `timer.started`, `timer.fired`, `timer.cancelled`, `signal.received`, `step.completed`, `step.failed`, `step.cancelled` | [wait.md](steps/wait.md) |
| `human` | `human-task.created`, `timer.started`, `human-task.claimed`, `human-task.delegated`, `human-task.answered`, `timer.fired`, `human-task.overdue`, `human-task.escalated`, `human-task.timed-out`, `timer.cancelled`, `human-task.cancelled`, `step.completed`, `step.failed`, `step.cancelled` | [human.md](steps/human.md) |
| `set` | `step.completed`, `step.failed` | [set.md](steps/set.md) |
| `end` | `step.completed`, `step.failed`; in the graph of the process, then `run.completed` or `run.failed` | [end.md](steps/end.md) |

A `step.started` and an executor's result can also arrive after an activation ended; they are recorded and have no effect.

## Lifecycle events of state triggers

A trigger of the type `state` ([`state`](../docs/manifests/trigger.md#state)) names lifecycle events of the runs of a process. This table is where they are defined in terms of the history: a lifecycle event occurs when the history of a watched run records the event in the second column. A watched run is never a shadow run, one whose `run.started` has `shadow`, nor the child of one, whose `run.started` has it too: no event of such a history is a lifecycle event, and the host excludes it before it dispatches anything ([H-TRIG-35](host/triggers.md#state)).

| Lifecycle event | Occurs with |
| --- | --- |
| `run-started` | `run.started` |
| `run-completed` | `run.completed` |
| `run-failed` | `run.failed` |
| `run-cancelled` | `run.cancelled` |
| `state-changed` | a `step.completed` with `state`, when that state differs from the state before it |
| `step-completed` | a `step.completed` of an activation of the step |
| `step-failed` | a `step.failed` that is final: the activation fails with it ([I-STATE-2](interpreter.md#the-state-of-a-run)) |
| `task-created` | `human-task.created` |
| `task-overdue` | `human-task.overdue` |
| `task-answered` | `human-task.answered` |

The steps that a `steps` filter of the trigger names are matched by the step identifier of the activation's last frame ([E-ID-4](#identifiers)).

The lifecycle event `drift-breached` is not in this table: it occurs with no event of a history, but when a host records the event [`drift.breached`](host/drift.md#the-event) about a version, which lies outside every history and has its own schema, [`host-event.schema.json`](../schemas/semantics/host-event.schema.json).

## Shared values

These values are defined in the `$defs` of [`schemas/common/run.schema.json`](../schemas/common/run.schema.json), whose root is the identifier of a run; the schemas of events and of commands refer to them there.

| Name | Value |
| --- | --- |
| (root) | The identifier of a run; the same as `runId`. |
| `sequence` | The position of an event in the history of its run: 1 for the first event, and one more than the previous event for every later one, without gaps. |
| `time` | The instant at which the engine appended the event, read from the engine's clock, as a `timestamp`: an RFC 3339 date-time in UTC with the suffix `Z`, on a day of the Gregorian calendar. It is a record for people and tools; the interpreter never reads it. |
| `timestamp` | An instant as an RFC 3339 date-time in UTC with the suffix `Z`: a day that exists in the Gregorian calendar, 29 February only in a leap year, and a second of 60 only at 23:59:60, where a leap second is inserted. At most nine digits of a fraction of a second. |
| `cause` | The sequence number of the event whose reaction emitted the command. An event that a command produced carries the cause of that command; an event that came from outside the interpreter has none. |
| `redacted` | The payload values of the event that payload capture reduced in this copy of the history: a map from the JSON pointer of each reduced value within the event, such as `/input` or `/error/payload`, to what was kept of it. A reduced value stays in its place as `null`. The map is open because its keys are the places of the event's payload values. Explained in semantics/events.md. |
| `redaction` | What payload capture kept of one reduced payload value, discriminated by `capture`: its digest and length, or nothing but the fact that there was a value. |
| `redactionNone` | The value was reduced under the capture mode `none`: nothing of it is kept but the fact that there was one. |
| `redactionDigest` | The value was reduced under the capture mode `digest`: its digest and the length of its canonical JSON are kept, so that two values can be compared without either being kept. |
| `runId` | The identifier of a run, at most 128 characters: for a run that a trigger started, letters, digits, `.`, `_` and `-` chosen by the engine, beginning with a letter or a digit; for a child run, the identifier of its parent, `~` and a number, as defined in semantics/events.md. It never contains `/`. |
| `stepId` | The identifier of a step in the graph that declares it. |
| `branchName` | The name of a branch of a parallel step, which has the form of a step identifier. |
| `activation` | The identifier of one activation of a step: the step identifier and its visit number, preceded by the activations of the enclosing map items and parallel branches, at most 1024 characters, as defined in semantics/events.md. |
| `attempt` | The number of an attempt of an activation or of a model call, counted from 1. |
| `turn` | The number of a turn of an agent, counted from 1. A turn is one model call and the tool calls its response requests. |
| `callIndex` | The position of a tool call in the response of the model that requested it, counted from 0. |
| `timerId` | The identifier of a timer: the activation it belongs to, optionally the model call it belongs to, and its purpose, at most 1100 characters, as defined in semantics/events.md. |
| `idempotencyKey` | The idempotency key of an invocation: the run identifier, `/`, the activation and, for a call of an agent or of a guardrail, `/` and the call, at most 1300 characters. It is the same for every attempt of the invocation. |
| `digest` | The content digest of a manifest: `sha256:` and 64 lower-case hexadecimal digits. |
| `pinnedKind` | The kind of a pinned manifest. |
| `pin` | One manifest pinned for the run: its kind, the package that holds it, and its name, version and content digest. |
| `resolution` | How one reference written in a manifest was resolved when the run started: the package whose manifest wrote it, the reference as written, and the kind, package, name, version and digest of the manifest it resolved to. A run has one resolution for each package, reference and kind. |
| `errorType` | The type of an error, as the process chapter defines error types. The core error types are listed in semantics/events.md. |
| `error` | A typed error: what went wrong, as a type a process can route on, an optional message for people and an optional payload. It is the value a step that `onError` routes to reads as `steps.<id>.error`. |
| `principal` | A person or a group of people: `user:` or `group:` followed by an identifier, as a human step names its assignees. |
| `principals` | The people and groups a human task is assigned to, at least one, each once. |
| `stepKind` | The kind of a step. |
| `durationMs` | A length of time in milliseconds. |
| `count` | A number of items. |
| `branchNames` | Names of branches of a parallel step, in ascending code-point order, each once. |
| `signalName` | The name of a signal: a kebab-case name of at most 63 characters. |
| `effects` | Effect names, each once. |
| `invocation` | Present when the engine is to deliver the invocation of the pinned skill to an executor. It carries the idempotency key the executor gives the skill. |
| `toolCall` | One tool call that a model requested: the name of the tool, which is the name of a skill, and its arguments. |
| `usage` | What a model call consumed, as reported by the engine. |
| `guardrailCheck` | Which value of an agent a guardrail checks: its `input`, before the first turn, or its `output`, before it is returned. |
| `guardrail` | One guardrail of an agent: the value it checks and its position among the guardrails of the policy that check that value, counted from 0. |
| `processPin` | The process a run executes, pinned: the package that holds it, and its name, version and content digest. |

## The events at a glance

| Event | Produced by |
| --- | --- |
| [`run.started`](#runstarted) | the engine, from outside |
| [`run.cancel-requested`](#runcancel-requested) | the engine, from outside |
| [`run.completed`](#runcompleted) | [`complete-run`](commands.md#complete-run) |
| [`run.failed`](#runfailed) | [`fail-run`](commands.md#fail-run) |
| [`run.cancelled`](#runcancelled) | [`cancel-run`](commands.md#cancel-run) |
| [`step.scheduled`](#stepscheduled) | [`schedule-step`](commands.md#schedule-step) |
| [`step.started`](#stepstarted) | the engine, from outside |
| [`step.completed`](#stepcompleted) | [`complete-step`](commands.md#complete-step), or an executor's result |
| [`step.failed`](#stepfailed) | [`fail-step`](commands.md#fail-step), or an executor's result |
| [`step.retry-scheduled`](#stepretry-scheduled) | [`schedule-retry`](commands.md#schedule-retry) |
| [`step.cancelled`](#stepcancelled) | [`cancel-step`](commands.md#cancel-step) |
| [`timer.started`](#timerstarted) | [`start-timer`](commands.md#start-timer) |
| [`timer.fired`](#timerfired) | the engine, from outside |
| [`timer.cancelled`](#timercancelled) | [`cancel-timer`](commands.md#cancel-timer) |
| [`signal.received`](#signalreceived) | the engine, from outside |
| [`human-task.created`](#human-taskcreated) | [`create-human-task`](commands.md#create-human-task) |
| [`human-task.claimed`](#human-taskclaimed) | the engine, from outside |
| [`human-task.delegated`](#human-taskdelegated) | the engine, from outside |
| [`human-task.answered`](#human-taskanswered) | the engine, from outside |
| [`human-task.escalated`](#human-taskescalated) | [`escalate-human-task`](commands.md#escalate-human-task) |
| [`human-task.timed-out`](#human-tasktimed-out) | [`time-out-human-task`](commands.md#time-out-human-task) |
| [`human-task.overdue`](#human-taskoverdue) | [`mark-human-task-overdue`](commands.md#mark-human-task-overdue) |
| [`human-task.cancelled`](#human-taskcancelled) | [`cancel-human-task`](commands.md#cancel-human-task) |
| [`agent.model-call-requested`](#agentmodel-call-requested) | [`call-model`](commands.md#call-model) |
| [`agent.model-call-completed`](#agentmodel-call-completed) | the engine, from outside |
| [`agent.model-call-failed`](#agentmodel-call-failed) | the engine, from outside |
| [`agent.tool-call-requested`](#agenttool-call-requested) | [`call-tool`](commands.md#call-tool) |
| [`agent.tool-call-completed`](#agenttool-call-completed) | the engine, from outside |
| [`agent.tool-call-failed`](#agenttool-call-failed) | [`reject-tool-call`](commands.md#reject-tool-call), or an executor's result |
| [`agent.approval-requested`](#agentapproval-requested) | [`request-approval`](commands.md#request-approval) |
| [`agent.approval-granted`](#agentapproval-granted) | the engine, from outside |
| [`agent.approval-denied`](#agentapproval-denied) | the engine, from outside |
| [`agent.guardrail-requested`](#agentguardrail-requested) | [`call-guardrail`](commands.md#call-guardrail) |
| [`agent.guardrail-completed`](#agentguardrail-completed) | the engine, from outside |
| [`agent.guardrail-failed`](#agentguardrail-failed) | the engine, from outside |
| [`map.started`](#mapstarted) | [`start-map`](commands.md#start-map) |
| [`map.joined`](#mapjoined) | [`join-map`](commands.md#join-map) |
| [`parallel.started`](#parallelstarted) | [`start-parallel`](commands.md#start-parallel) |
| [`parallel.joined`](#paralleljoined) | [`join-parallel`](commands.md#join-parallel) |
| [`subprocess.started`](#subprocessstarted) | [`start-subprocess`](commands.md#start-subprocess) |
| [`subprocess.completed`](#subprocesscompleted) | the engine, from outside |
| [`subprocess.failed`](#subprocessfailed) | the engine, from outside |
| [`subprocess.cancel-requested`](#subprocesscancel-requested) | [`cancel-subprocess`](commands.md#cancel-subprocess) |

## Catalogue of events

Each event lists its members besides `type`, `sequence`, `time`, `cause` and `redacted`. "Filled in by the engine" marks a member that the command does not carry and the engine adds when it applies the command.

### `run.started`

The run was created. It is the first event of every history: it pins the process and every manifest the run can reach, and records the input, the environment and what started the run.

Recorded by the engine from outside the interpreter. Example: [`run-started.yaml`](../examples/valid/event/run-started.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `runId` | [`runId`](#shared-values) | yes | The identifier of the run. |
| `process` | [`processPin`](#shared-values) | yes | The process the run executes. |
| `input` | any JSON value | yes | The input of the run, valid against the input type of the process. Payload. |
| `pins` | array of [`resolution`](#shared-values) | yes | Every reference reachable from the process, resolved to a version and a digest. The run uses these manifests and no others for its whole life. |
| `environment` | `name` | yes | The name of the environment the run executes in. |
| `trigger` | object | no | What started the run. Absent for a run that another run started as a subprocess. |
| `parent` | object | no | The step of another run that started this run as a subprocess. Absent for a run that a trigger started. |
| `shadow` | object | no | Present when the run is a [shadow run](host/rollouts.md#shadow-runs): `runId` is the run started through the channel whose input it was started with. A child run of a shadow run has the same `shadow` ([C-APPLY-9](commands.md#child-runs)). |

### `run.cancel-requested`

Someone asked for the run to be cancelled, through the control interface of the engine or because the parent of the run was cancelled.

Recorded by the engine from outside the interpreter. Example: [`run-cancel-requested.yaml`](../examples/valid/event/run-cancel-requested.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `reason` | string | no | Why the cancellation was asked for, for a human reader. |
| `by` | [`principal`](#shared-values) | no | Who asked for it, when it was a person. |

### `run.completed`

The run ended successfully with an output. It is a final event: nothing follows it that changes the run.

Produced by the command [`complete-run`](commands.md#complete-run). Example: [`run-completed.yaml`](../examples/valid/event/run-completed.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `output` | any JSON value | yes | The output of the run, valid against the output type of the process. Payload. |

### `run.failed`

The run ended with a typed error. It is a final event.

Produced by the command [`fail-run`](commands.md#fail-run). Example: [`run-failed.yaml`](../examples/valid/event/run-failed.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `error` | [`error`](#shared-values) | yes | Why the run failed. |

### `run.cancelled`

The run ended because it was cancelled. It is a final event.

Produced by the command [`cancel-run`](commands.md#cancel-run). Example: [`run-cancelled.yaml`](../examples/valid/event/run-cancelled.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `reason` | string | no | The reason given with the request, when there was one. |

### `step.scheduled`

An attempt of an activation began. For the first attempt this is the moment the step was entered. For a skill step whose input could be evaluated, the engine delivers the invocation to an executor.

Produced by the command [`schedule-step`](commands.md#schedule-step). Example: [`step-scheduled.yaml`](../examples/valid/event/step-scheduled.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](#shared-values) | yes | The activation the event is about. |
| `attempt` | [`attempt`](#shared-values) | yes | The attempt that began. |
| `kind` | [`stepKind`](#shared-values) | yes | The kind of the step. |
| `uses` | [`pin`](#shared-values) | no | The skill, agent or process the step uses, as pinned for the run. |
| `input` | any JSON value | no | The input the step gives the skill, agent or process it uses, evaluated from the step's input mapping. Payload. |
| `invocation` | [`invocation`](#shared-values) | no | Present when the engine delivers the invocation to an executor. |

### `step.started`

An executor began to execute an attempt of a skill step. An engine may record it more than once for one attempt when it delivers the invocation again.

Recorded by the engine from outside the interpreter. Example: [`step-started.yaml`](../examples/valid/event/step-started.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](#shared-values) | yes | The activation the event is about. |
| `attempt` | [`attempt`](#shared-values) | yes | The attempt of the activation. |

### `step.completed`

An activation completed. For a skill step the executor reports it; for every other kind the interpreter decides it.

Recorded by the engine from the result an executor reports for a skill step, or produced by the command [`complete-step`](commands.md#complete-step). Example: [`step-completed.yaml`](../examples/valid/event/step-completed.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](#shared-values) | yes | The activation the event is about. |
| `attempt` | [`attempt`](#shared-values) | yes | The attempt that completed. |
| `output` | any JSON value | no | The output of the step: the value of `steps.<id>.output` from now on. Absent for a branch or a set step, which have no output. Payload. |
| `state` | any JSON value | no | The state of the run after the step, for a set step. Payload. |
| `next` | [`stepId`](#shared-values) | no | The step that the branch step chose, for a branch step. |
| `signal` | [`sequence`](#shared-values) | no | The sequence number of the signal event the step consumed, for a wait step on a signal. |

### `step.failed`

An attempt of an activation failed with a typed error. For a skill step the executor reports it; otherwise the interpreter decides it.

Recorded by the engine from the result an executor reports for a skill step, or produced by the command [`fail-step`](commands.md#fail-step). Example: [`step-failed.yaml`](../examples/valid/event/step-failed.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](#shared-values) | yes | The activation the event is about. |
| `attempt` | [`attempt`](#shared-values) | yes | The attempt that failed. |
| `error` | [`error`](#shared-values) | yes | Why the attempt failed. |

### `step.retry-scheduled`

The interpreter decided to try a failed attempt again after a delay. The engine starts the retry timer and records `timer.fired` for it when the delay has passed.

Produced by the command [`schedule-retry`](commands.md#schedule-retry). Example: [`step-retry-scheduled.yaml`](../examples/valid/event/step-retry-scheduled.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](#shared-values) | yes | The activation the event is about. |
| `attempt` | [`attempt`](#shared-values) | yes | The attempt that will be made. |
| `turn` | [`turn`](#shared-values) | no | The turn whose model call is retried, for an agent step. |
| `delay` | [`durationMs`](#shared-values) | yes | The delay before the attempt, in milliseconds. |
| `timer` | [`timerId`](#shared-values) | yes | The retry timer. |
| `fireAt` | [`timestamp`](#shared-values) | yes, filled in by the engine | When the timer will fire, computed by the engine from its clock and the delay. |

### `step.cancelled`

An activation ended because it was cancelled. The engine stops whatever it still executes for the activation; a result that arrives later is recorded and has no effect.

Produced by the command [`cancel-step`](commands.md#cancel-step). Example: [`step-cancelled.yaml`](../examples/valid/event/step-cancelled.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](#shared-values) | yes | The activation the event is about. |
| `reason` | `run-cancelled` or `join` or `timeout` | yes | Why it was cancelled: the run was cancelled (`run-cancelled`), the join of the enclosing map or parallel step no longer needs it (`join`), or the enclosing step timed out (`timeout`). |

### `timer.started`

A timer was started. The engine records `timer.fired` when it is due, unless it is cancelled first.

Produced by the command [`start-timer`](commands.md#start-timer). Example: [`timer-started.yaml`](../examples/valid/event/timer-started.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `timer` | [`timerId`](#shared-values) | yes | The timer. |
| `duration` | [`durationMs`](#shared-values) | no | The length of the timer in milliseconds, when it was started with a length. |
| `at` | [`timestamp`](#shared-values) | no | The instant the timer was started for, when it was started with an instant. |
| `fireAt` | [`timestamp`](#shared-values) | yes, filled in by the engine | When the timer will fire, computed by the engine. |

### `timer.fired`

A timer became due. This is how time enters the run.

Recorded by the engine from outside the interpreter. Example: [`timer-fired.yaml`](../examples/valid/event/timer-fired.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `timer` | [`timerId`](#shared-values) | yes | The timer that fired. |

### `timer.cancelled`

A timer was cancelled before it fired.

Produced by the command [`cancel-timer`](commands.md#cancel-timer). Example: [`timer-cancelled.yaml`](../examples/valid/event/timer-cancelled.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `timer` | [`timerId`](#shared-values) | yes | The timer that was cancelled. |

### `signal.received`

A signal was sent to the run. It stays available until a wait step on a signal of its name consumes it.

Recorded by the engine from outside the interpreter. Example: [`signal-received.yaml`](../examples/valid/event/signal-received.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `name` | [`signalName`](#shared-values) | yes | The name of the signal. |
| `payload` | any JSON value | no | The data sent with the signal. Payload. |
| `by` | [`principal`](#shared-values) | no | Who sent it, when it was a person. |

### `human-task.created`

A task for people was created for a human step. The engine makes it visible to the assignees.

Produced by the command [`create-human-task`](commands.md#create-human-task). Example: [`human-task-created.yaml`](../examples/valid/event/human-task-created.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](#shared-values) | yes | The human step the task belongs to. It identifies the task. |
| `title` | string | yes | The title of the task, evaluated from the step's template. |
| `instructions` | string | no | What the assignees are asked to do, evaluated from the step's template, when the step has instructions. |
| `assignees` | [`principals`](#shared-values) | yes | Who may claim and answer the task. |

### `human-task.claimed`

An assignee claimed the task. From now on only the claimant may answer or delegate it.

Recorded by the engine from outside the interpreter. Example: [`human-task-claimed.yaml`](../examples/valid/event/human-task-claimed.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](#shared-values) | yes | The human step the task belongs to. |
| `by` | [`principal`](#shared-values) | yes | Who claimed the task. |

### `human-task.delegated`

The claimant handed the task to another user, who becomes its claimant. A task without a claimant cannot be delegated.

Recorded by the engine from outside the interpreter. Example: [`human-task-delegated.yaml`](../examples/valid/event/human-task-delegated.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](#shared-values) | yes | The human step the task belongs to. |
| `by` | [`principal`](#shared-values) | yes | Who delegated the task. |
| `to` | [`principal`](#shared-values) | yes | Who the task was delegated to. |

### `human-task.answered`

Someone who may answer the task answered it. The engine records only an answer that is valid against the form type of the step.

Recorded by the engine from outside the interpreter. Example: [`human-task-answered.yaml`](../examples/valid/event/human-task-answered.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](#shared-values) | yes | The human step the task belongs to. |
| `by` | [`principal`](#shared-values) | yes | Who answered. |
| `answer` | any JSON value | yes | The answer, valid against the form type of the step. Payload. |

### `human-task.escalated`

The timeout of the task passed and the task was escalated: it is assigned to other assignees, in place of the first, with a new timeout.

Produced by the command [`escalate-human-task`](commands.md#escalate-human-task). Example: [`human-task-escalated.yaml`](../examples/valid/event/human-task-escalated.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](#shared-values) | yes | The human step the task belongs to. |
| `level` | integer | yes | The escalation level reached: 1, the one escalation a human step can have. |
| `assignees` | [`principals`](#shared-values) | yes | Who may claim and answer the task from now on. |

### `human-task.timed-out`

A timeout of the task passed without an answer, and the task was closed instead of escalated. The step then completes with the answer that `onTimeout` gives, or fails: with `timeout`, or because the assignees of the escalation or the answer could not be used.

Produced by the command [`time-out-human-task`](commands.md#time-out-human-task). Example: [`human-task-timed-out.yaml`](../examples/valid/event/human-task-timed-out.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](#shared-values) | yes | The human step the task belongs to. |
| `level` | integer | yes | The escalation level whose timeout passed: 0 for the first, 1 after the escalation. |

### `human-task.overdue`

The task passed its due time without an answer. It stays open and nothing else changes; the engine tells the assignees.

Produced by the command [`mark-human-task-overdue`](commands.md#mark-human-task-overdue). Example: [`human-task-overdue.yaml`](../examples/valid/event/human-task-overdue.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](#shared-values) | yes | The human step the task belongs to. |

### `human-task.cancelled`

The task was withdrawn because its step was cancelled. The engine removes it from the assignees.

Produced by the command [`cancel-human-task`](commands.md#cancel-human-task). Example: [`human-task-cancelled.yaml`](../examples/valid/event/human-task-cancelled.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](#shared-values) | yes | The human step the task belongs to. |

### `agent.model-call-requested`

The interpreter asked for one model call of an agent step. The engine sends the conversation so far to the model of the agent.

Produced by the command [`call-model`](commands.md#call-model). Example: [`agent-model-call-requested.yaml`](../examples/valid/event/agent-model-call-requested.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](#shared-values) | yes | The agent step. |
| `turn` | [`turn`](#shared-values) | yes | The turn the call begins. |
| `attempt` | [`attempt`](#shared-values) | yes | The attempt of the model call. |
| `idempotencyKey` | [`idempotencyKey`](#shared-values) | yes | The idempotency key of the call. |

### `agent.model-call-completed`

The model answered. Exactly one of `output` and `toolCalls` is present: the model either gave its final output or asked for tools to be called.

Recorded by the engine from outside the interpreter. Example: [`agent-model-call-completed.yaml`](../examples/valid/event/agent-model-call-completed.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](#shared-values) | yes | The agent step. |
| `turn` | [`turn`](#shared-values) | yes | The turn of the call. |
| `attempt` | [`attempt`](#shared-values) | yes | The attempt of the model call. |
| `output` | any JSON value | no | The final output the model gave. Payload. |
| `toolCalls` | array of [`toolCall`](#shared-values) | no | The tool calls the model asked for, in its order. Payload. |
| `usage` | [`usage`](#shared-values) | yes | What the call consumed. |

### `agent.model-call-failed`

A model call failed: the provider could not be reached, refused the request or returned something the engine could not read.

Recorded by the engine from outside the interpreter. Example: [`agent-model-call-failed.yaml`](../examples/valid/event/agent-model-call-failed.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](#shared-values) | yes | The agent step. |
| `turn` | [`turn`](#shared-values) | yes | The turn of the call. |
| `attempt` | [`attempt`](#shared-values) | yes | The attempt of the model call. |
| `error` | [`error`](#shared-values) | yes | Why the call failed. |

### `agent.tool-call-requested`

The interpreter asked for one tool call of an agent step. The engine delivers the invocation of the skill to an executor.

Produced by the command [`call-tool`](commands.md#call-tool). Example: [`agent-tool-call-requested.yaml`](../examples/valid/event/agent-tool-call-requested.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](#shared-values) | yes | The agent step. |
| `turn` | [`turn`](#shared-values) | yes | The turn whose response asked for the call. |
| `index` | [`callIndex`](#shared-values) | yes | The position of the call in that response. |
| `skill` | [`pin`](#shared-values) | yes | The skill that is called, as pinned for the run. |
| `arguments` | any JSON value | yes | The input of the skill. Payload. |
| `idempotencyKey` | [`idempotencyKey`](#shared-values) | yes | The idempotency key of the call. |

### `agent.tool-call-completed`

A tool call completed with the output of its skill, valid against the skill's output type.

Recorded by the engine from outside the interpreter. Example: [`agent-tool-call-completed.yaml`](../examples/valid/event/agent-tool-call-completed.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](#shared-values) | yes | The agent step. |
| `turn` | [`turn`](#shared-values) | yes | The turn of the call. |
| `index` | [`callIndex`](#shared-values) | yes | The position of the call. |
| `output` | any JSON value | yes | The output of the skill. Payload. |

### `agent.tool-call-failed`

A tool call failed: its skill reported an error, or the interpreter rejected the call before it was made. The error is given to the model as the result of the call.

Recorded by the engine from the result an executor reports, or produced by the command [`reject-tool-call`](commands.md#reject-tool-call). Example: [`agent-tool-call-failed.yaml`](../examples/valid/event/agent-tool-call-failed.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](#shared-values) | yes | The agent step. |
| `turn` | [`turn`](#shared-values) | yes | The turn of the call. |
| `index` | [`callIndex`](#shared-values) | yes | The position of the call. |
| `error` | [`error`](#shared-values) | yes | Why the call failed. |

### `agent.approval-requested`

A tool call, or the call of a guardrail, needs a person's approval because the policy of the agent requires it for an effect of the skill. The engine asks for the approval; the call waits. Exactly one of `guardrail` and the pair `turn` and `index` is present.

Produced by the command [`request-approval`](commands.md#request-approval). Example: [`agent-approval-requested.yaml`](../examples/valid/event/agent-approval-requested.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](#shared-values) | yes | The agent step. |
| `turn` | [`turn`](#shared-values) | no | The turn of the tool call. |
| `index` | [`callIndex`](#shared-values) | no | The position of the tool call. |
| `guardrail` | [`guardrail`](#shared-values) | no | The guardrail, when the call is that of a guardrail. |
| `skill` | [`pin`](#shared-values) | yes | The skill that would be called. |
| `effects` | [`effects`](#shared-values) | yes | The effects of the skill that the policy requires an approval for. |
| `arguments` | any JSON value | yes | The input the skill would be called with. Payload. |

### `agent.approval-granted`

A person approved the call. It identifies the call as its `agent.approval-requested` does.

Recorded by the engine from outside the interpreter. Example: [`agent-approval-granted.yaml`](../examples/valid/event/agent-approval-granted.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](#shared-values) | yes | The agent step. |
| `turn` | [`turn`](#shared-values) | no | The turn of the tool call. |
| `index` | [`callIndex`](#shared-values) | no | The position of the tool call. |
| `guardrail` | [`guardrail`](#shared-values) | no | The guardrail, when the call is that of a guardrail. |
| `by` | [`principal`](#shared-values) | yes | Who approved. |

### `agent.approval-denied`

A person refused the call, which is not made. A refused tool call is given to the model as its result; a refused guardrail fails the step. It identifies the call as its `agent.approval-requested` does.

Recorded by the engine from outside the interpreter. Example: [`agent-approval-denied.yaml`](../examples/valid/event/agent-approval-denied.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](#shared-values) | yes | The agent step. |
| `turn` | [`turn`](#shared-values) | no | The turn of the tool call. |
| `index` | [`callIndex`](#shared-values) | no | The position of the tool call. |
| `guardrail` | [`guardrail`](#shared-values) | no | The guardrail, when the call is that of a guardrail. |
| `by` | [`principal`](#shared-values) | yes | Who refused. |
| `reason` | string | no | Why, for the model and for people. |

### `agent.guardrail-requested`

The interpreter asked for a guardrail of the agent to be called with the value it checks. The engine delivers the invocation of the guardrail's skill to an executor.

Produced by the command [`call-guardrail`](commands.md#call-guardrail). Example: [`agent-guardrail-requested.yaml`](../examples/valid/event/agent-guardrail-requested.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](#shared-values) | yes | The agent step. |
| `guardrail` | [`guardrail`](#shared-values) | yes | The guardrail. |
| `skill` | [`pin`](#shared-values) | yes | The skill of the guardrail, as pinned for the run. |
| `value` | any JSON value | yes | The value the guardrail checks: the input of the agent, or the output the model returned. Payload. |
| `idempotencyKey` | [`idempotencyKey`](#shared-values) | yes | The idempotency key of the call. |

### `agent.guardrail-completed`

A guardrail returned its verdict, valid against the verdict type.

Recorded by the engine from outside the interpreter. Example: [`agent-guardrail-completed.yaml`](../examples/valid/event/agent-guardrail-completed.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](#shared-values) | yes | The agent step. |
| `guardrail` | [`guardrail`](#shared-values) | yes | The guardrail. |
| `verdict` | any JSON value | yes | The verdict: `pass`, and an optional `reason`. Payload. |

### `agent.guardrail-failed`

The skill of a guardrail failed and gave no verdict.

Recorded by the engine from outside the interpreter. Example: [`agent-guardrail-failed.yaml`](../examples/valid/event/agent-guardrail-failed.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](#shared-values) | yes | The agent step. |
| `guardrail` | [`guardrail`](#shared-values) | yes | The guardrail. |
| `error` | [`error`](#shared-values) | yes | Why the guardrail failed. |

### `map.started`

A map step fanned out: it evaluated its list of items and began to run its sub-graph for them.

Produced by the command [`start-map`](commands.md#start-map). Example: [`map-started.yaml`](../examples/valid/event/map-started.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](#shared-values) | yes | The map step. |
| `items` | array | yes | The items, in the order of the list. Payload. |
| `concurrency` | integer | no | The most items that run at once. Absent when the step is unbounded. |

### `map.joined`

A map step joined: no item runs any more, and the step completes or fails next.

Produced by the command [`join-map`](commands.md#join-map). Example: [`map-joined.yaml`](../examples/valid/event/map-joined.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](#shared-values) | yes | The map step. |
| `completed` | [`count`](#shared-values) | yes | How many items completed. |
| `failed` | [`count`](#shared-values) | yes | How many items failed. |
| `cancelled` | [`count`](#shared-values) | yes | How many items were cancelled or never started. |

### `parallel.started`

A parallel step fanned out: it began to run every branch.

Produced by the command [`start-parallel`](commands.md#start-parallel). Example: [`parallel-started.yaml`](../examples/valid/event/parallel-started.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](#shared-values) | yes | The parallel step. |
| `branches` | [`branchNames`](#shared-values) | yes | The branches, in ascending code-point order of their names. |

### `parallel.joined`

A parallel step joined: no branch runs any more, and the step completes or fails next.

Produced by the command [`join-parallel`](commands.md#join-parallel). Example: [`parallel-joined.yaml`](../examples/valid/event/parallel-joined.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](#shared-values) | yes | The parallel step. |
| `join` | `all` or `first` | yes | The join of the step. |
| `completed` | [`branchNames`](#shared-values) | yes | The branches that completed. |
| `failed` | [`branchNames`](#shared-values) | yes | The branches that failed. |
| `cancelled` | [`branchNames`](#shared-values) | yes | The branches that were cancelled. |

### `subprocess.started`

A run of another process was created for a subprocess step. The engine creates the child run, whose history begins with its own `run.started`.

Produced by the command [`start-subprocess`](commands.md#start-subprocess). Example: [`subprocess-started.yaml`](../examples/valid/event/subprocess-started.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](#shared-values) | yes | The subprocess step. |
| `attempt` | [`attempt`](#shared-values) | yes | The attempt of the step. |
| `process` | [`pin`](#shared-values) | yes | The process of the child run, as pinned for this run. |
| `mode` | `sync` or `detached` | yes | Whether the step waits for the child run (`sync`) or not (`detached`). |
| `runId` | [`runId`](#shared-values) | yes | The identifier of the child run, chosen by the interpreter. |

### `subprocess.completed`

The child run of a synchronous subprocess step completed.

Recorded by the engine from outside the interpreter. Example: [`subprocess-completed.yaml`](../examples/valid/event/subprocess-completed.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](#shared-values) | yes | The subprocess step. |
| `attempt` | [`attempt`](#shared-values) | yes | The attempt of the step. |
| `runId` | [`runId`](#shared-values) | yes | The child run. |
| `output` | any JSON value | yes | The output of the child run. Payload. |

### `subprocess.failed`

The child run of a synchronous subprocess step failed or was cancelled, or could not be created.

Recorded by the engine from outside the interpreter. Example: [`subprocess-failed.yaml`](../examples/valid/event/subprocess-failed.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](#shared-values) | yes | The subprocess step. |
| `attempt` | [`attempt`](#shared-values) | yes | The attempt of the step. |
| `runId` | [`runId`](#shared-values) | no | The child run, when it was created. |
| `error` | [`error`](#shared-values) | yes | The error of the child run, or why it could not be created; `cancelled` when it was cancelled. |

### `subprocess.cancel-requested`

The run asked for the child run of a synchronous subprocess step to be cancelled. The engine records `run.cancel-requested` in the child run.

Produced by the command [`cancel-subprocess`](commands.md#cancel-subprocess). Example: [`subprocess-cancel-requested.yaml`](../examples/valid/event/subprocess-cancel-requested.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](#shared-values) | yes | The subprocess step. |
| `attempt` | [`attempt`](#shared-values) | yes | The attempt of the step. |
| `runId` | [`runId`](#shared-values) | yes | The child run. |
