# Commands

A **command** is what the [interpreter](interpreter.md) decides: a request to the engine to do something — deliver an invocation, start a timer, show a task to people, end the run — and to record that it did. This chapter defines how an engine applies commands and lists every command with its members. The schema of a command is [`schemas/semantics/command.schema.json`](../schemas/semantics/command.schema.json); the events that commands produce are in [events.md](events.md).

The chapter is normative. The key words MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT, SHOULD, SHOULD NOT, RECOMMENDED, NOT RECOMMENDED, MAY and OPTIONAL are to be interpreted as described in BCP 14 ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) when, and only when, they appear in all capitals. Rule identifiers such as `C-APPLY-2` follow [the scheme of this directory](README.md#rule-identifiers).

## Contents

- [What a command is](#what-a-command-is)
- [Applying commands](#applying-commands)
- [Delivering and keeping invocations](#delivering-and-keeping-invocations)
- [Child runs](#child-runs)
- [The commands at a glance](#the-commands-at-a-glance)
- [Catalogue of commands](#catalogue-of-commands)

## What a command is

A command is a JSON object with a `type`, which selects its kind, a `cause` and the members its type defines. Every command records exactly one event, and each command type records one event type, given in the [catalogue](#catalogue-of-commands).

The `cause` of a command is the `sequence` of the event whose reaction emitted it ([I-REACT-2](interpreter.md#reactions)). It is copied into the event the command records, so that every event that a command produced says which event led to it. A command has no `sequence` and no `time`: it receives them when it is recorded.

Some commands only record a decision: `complete-step` and `join-map`, for instance, change nothing outside the history. Others also ask the engine to act on the world: `schedule-step` delivers an invocation to an executor, `start-timer` starts a timer, `create-human-task` shows a task to people. The [table](#the-commands-at-a-glance) says, for each command, what the engine does besides recording its event.

## Applying commands

**C-APPLY-1.** An engine MUST apply the commands that one call of the interpreter returns in the order in which they were returned, recording for each exactly one event, so that the event of the *i*-th command has the sequence *n* + *i*, where *n* is the sequence of the last event before the call. It MUST record all of them or none of them, as one change of the history, and MUST NOT record any other event among them ([E-ORD-2](events.md#ordering)).

**C-APPLY-2.** The event that a command records has the type the catalogue gives, the `cause` of the command, and every other member of the command with the same value, except where the catalogue says that a member is not copied. The engine adds `sequence` and `time`, and the members the catalogue of events marks as filled in by the engine.

**C-APPLY-3.** An engine MUST NOT change the content of a command, apply only part of it, or record a command event that the interpreter did not emit.

**C-APPLY-4.** An engine MUST perform what a command asks of the world only after its event is recorded. When the engine stops between the two, it performs it after it restarts, as [C-APPLY-8](#delivering-and-keeping-invocations) requires.

**C-APPLY-5.** A timer that `start-timer` starts with a `duration` is due at the engine's clock when it records `timer.started`, plus the duration; one started with `at` is due at that instant. The retry timer that `schedule-retry` starts is due at the engine's clock when it records `step.retry-scheduled`, plus the `delay`. The engine records the instant as `fireAt`. It MUST NOT record `timer.fired` for a timer before the timer is due, and SHOULD record it as soon as it is. A timer that is due when it is started, such as one started with an instant in the past or with the duration 0, fires at once.

**C-APPLY-6.** The commands that stop something — `fail-step`, `cancel-step`, `cancel-timer`, `cancel-human-task`, `cancel-subprocess` — end that thing in the run when their event is recorded, whatever happens outside: the attempt has failed, the activation is cancelled, the timer will not fire, the task is closed. The engine stops what still executes as far as it can. A result that arrives afterwards is recorded as [E-HIST-7](events.md#the-history) allows and has no effect.

## Delivering and keeping invocations

**C-APPLY-7.** When it applies these commands, an engine delivers an **invocation**:

| Command | What the engine delivers |
| --- | --- |
| `schedule-step` with `invocation` | To an executor of the pinned skill (`uses`): the `input`, the `attempt`, the idempotency key, and the connections and resolved secrets the skill declares, from the environment of the run. |
| `call-model` | To the model connection of the agent: the conversation of the agent step up to the turn ([I-AGENT-2](steps/agent.md)), with the idempotency key. |
| `call-tool` | To an executor of the pinned skill: the `arguments` as its input, the attempt 1, the idempotency key, and its connections and secrets. |
| `call-guardrail` | To an executor of the guardrail's skill: the `value` as its input, the attempt 1, the idempotency key, and its connections and secrets. |
| `request-approval` | As a task to the people the environment designates to approve: the skill, the effects and the arguments or the value. |
| `create-human-task`, `escalate-human-task`, `mark-human-task-overdue` | To the assignees: the task, its title, its instructions and its form, and that it is overdue. |

**C-APPLY-8.** An engine MUST keep every invocation alive until its result is recorded or the run gives it up. After a restart, or when an executor does not answer, it MUST deliver again every invocation that is still outstanding ([E-HIST-7](events.md#the-history)) and was not given up: an attempt of a skill step whose activation is active and whose attempt is the current one, a model call, tool call or guardrail of an active agent activation, an approval that is not decided, a task that is open, a timer that has neither fired nor been cancelled, and a child run that has not ended. Every step therefore executes at least once, and possibly more than once; the idempotency key ([E-KEY-1](events.md#the-idempotency-key)) is the same at every delivery. The result of the first execution that reports is recorded, and later ones are not.

## Child runs

**C-APPLY-9.** When it applies `start-subprocess`, an engine MUST create the child run with the identifier `runId` of the command, and record as its first event a `run.started` with:

- `runId` the identifier of the command, `process` the pinned process of the command without its `kind`, and `input` the input of the command;
- `pins` the resolutions of the parent run that the process of the command reaches ([I-RUN-3](interpreter.md#run-start)), from the package of that process and by their `from`, `reference` and `kind`, each unchanged and in the order of the parent's `pins`;
- `environment` the environment of the parent run;
- `parent` the parent's run identifier, the activation and attempt of the step, and the mode;
- no `trigger`;
- the `shadow` of the parent's `run.started` when it has one, so that the child of a [shadow run](host/rollouts.md#shadow-runs) is a shadow run too ([H-ROLL-13](host/rollouts.md#suppressed-effects)).

The child run then proceeds as every run does. When the child run of a step whose mode is `sync` cannot be created, the engine records `subprocess.failed` in the parent, with the child's identifier and the error type `unavailable`; for the mode `detached`, nothing is recorded in the parent ([E-HIST-7](events.md#the-history)).

**C-APPLY-10.** When a child run whose mode is `sync` ends, the engine MUST record in the parent run, for the activation and attempt of the step: `subprocess.completed` with the output of the child for `run.completed`, and `subprocess.failed` with the child's error for `run.failed` and with an error of type `cancelled` for `run.cancelled`. When the mode is `detached`, nothing is recorded in the parent.

**C-APPLY-11.** When it applies `cancel-subprocess`, an engine MUST record `run.cancel-requested` in the child run, unless the child run has ended.

## The commands at a glance

| Command | Records | What the engine does besides |
| --- | --- | --- |
| [`schedule-step`](#schedule-step) | [`step.scheduled`](events.md#stepscheduled) | delivers the invocation to an executor when `invocation` is present |
| [`complete-step`](#complete-step) | [`step.completed`](events.md#stepcompleted) | nothing |
| [`fail-step`](#fail-step) | [`step.failed`](events.md#stepfailed) | stops the attempt if it still executes |
| [`schedule-retry`](#schedule-retry) | [`step.retry-scheduled`](events.md#stepretry-scheduled) | starts the retry timer |
| [`cancel-step`](#cancel-step) | [`step.cancelled`](events.md#stepcancelled) | stops whatever still executes for the activation |
| [`start-timer`](#start-timer) | [`timer.started`](events.md#timerstarted) | starts the timer |
| [`cancel-timer`](#cancel-timer) | [`timer.cancelled`](events.md#timercancelled) | stops the timer |
| [`call-model`](#call-model) | [`agent.model-call-requested`](events.md#agentmodel-call-requested) | sends the conversation to the model |
| [`call-tool`](#call-tool) | [`agent.tool-call-requested`](events.md#agenttool-call-requested) | delivers the invocation of the skill to an executor |
| [`reject-tool-call`](#reject-tool-call) | [`agent.tool-call-failed`](events.md#agenttool-call-failed) | nothing |
| [`request-approval`](#request-approval) | [`agent.approval-requested`](events.md#agentapproval-requested) | asks a person for the approval |
| [`call-guardrail`](#call-guardrail) | [`agent.guardrail-requested`](events.md#agentguardrail-requested) | delivers the invocation of the guardrail's skill to an executor |
| [`start-map`](#start-map) | [`map.started`](events.md#mapstarted) | nothing |
| [`join-map`](#join-map) | [`map.joined`](events.md#mapjoined) | nothing |
| [`start-parallel`](#start-parallel) | [`parallel.started`](events.md#parallelstarted) | nothing |
| [`join-parallel`](#join-parallel) | [`parallel.joined`](events.md#paralleljoined) | nothing |
| [`start-subprocess`](#start-subprocess) | [`subprocess.started`](events.md#subprocessstarted) | creates the child run |
| [`cancel-subprocess`](#cancel-subprocess) | [`subprocess.cancel-requested`](events.md#subprocesscancel-requested) | records `run.cancel-requested` in the child run |
| [`create-human-task`](#create-human-task) | [`human-task.created`](events.md#human-taskcreated) | shows the task to its assignees |
| [`mark-human-task-overdue`](#mark-human-task-overdue) | [`human-task.overdue`](events.md#human-taskoverdue) | tells the assignees |
| [`escalate-human-task`](#escalate-human-task) | [`human-task.escalated`](events.md#human-taskescalated) | shows the task to the new assignees |
| [`time-out-human-task`](#time-out-human-task) | [`human-task.timed-out`](events.md#human-tasktimed-out) | closes the task |
| [`cancel-human-task`](#cancel-human-task) | [`human-task.cancelled`](events.md#human-taskcancelled) | withdraws the task |
| [`complete-run`](#complete-run) | [`run.completed`](events.md#runcompleted) | reports the end to the parent run, if any |
| [`fail-run`](#fail-run) | [`run.failed`](events.md#runfailed) | reports the end to the parent run, if any |
| [`cancel-run`](#cancel-run) | [`run.cancelled`](events.md#runcancelled) | reports the end to the parent run, if any |

## Catalogue of commands

Each command lists its members besides `type` and `cause`.

### `schedule-step`

Begin an attempt of an activation. For a skill step that carries `invocation`, also deliver the invocation of the pinned skill, with the input, the attempt and the idempotency key, to an executor.

Records [`step.scheduled`](events.md#stepscheduled). Example: [`schedule-step.yaml`](../examples/valid/command/schedule-step.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](events.md#shared-values) | yes | The activation the event is about. |
| `attempt` | [`attempt`](events.md#shared-values) | yes | The attempt that began. |
| `kind` | [`stepKind`](events.md#shared-values) | yes | The kind of the step. |
| `uses` | [`pin`](events.md#shared-values) | no | The skill, agent or process the step uses, as pinned for the run. |
| `input` | any JSON value | no | The input the step gives the skill, agent or process it uses, evaluated from the step's input mapping. Payload. |
| `invocation` | [`invocation`](events.md#shared-values) | no | Present when the engine delivers the invocation to an executor. |

### `complete-step`

Record that an activation completed with an output.

Records [`step.completed`](events.md#stepcompleted). Example: [`complete-step.yaml`](../examples/valid/command/complete-step.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](events.md#shared-values) | yes | The activation the event is about. |
| `attempt` | [`attempt`](events.md#shared-values) | yes | The attempt that completed. |
| `output` | any JSON value | no | The output of the step: the value of `steps.<id>.output` from now on. Absent for a branch or a set step, which have no output. Payload. |
| `state` | any JSON value | no | The state of the run after the step, for a set step. Payload. |
| `next` | [`stepId`](events.md#shared-values) | no | The step that the branch step chose, for a branch step. |
| `signal` | [`sequence`](events.md#shared-values) | no | The sequence number of the signal event the step consumed, for a wait step on a signal. |

### `fail-step`

Record that an attempt failed with a typed error. When the attempt is still executing somewhere, stop it.

Records [`step.failed`](events.md#stepfailed). Example: [`fail-step.yaml`](../examples/valid/command/fail-step.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](events.md#shared-values) | yes | The activation the event is about. |
| `attempt` | [`attempt`](events.md#shared-values) | yes | The attempt that failed. |
| `error` | [`error`](events.md#shared-values) | yes | Why the attempt failed. |

### `schedule-retry`

Arrange for a failed attempt to be tried again after a delay: start the retry timer.

Records [`step.retry-scheduled`](events.md#stepretry-scheduled). The engine fills in `fireAt`. Example: [`schedule-retry.yaml`](../examples/valid/command/schedule-retry.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](events.md#shared-values) | yes | The activation the event is about. |
| `attempt` | [`attempt`](events.md#shared-values) | yes | The attempt that will be made. |
| `turn` | [`turn`](events.md#shared-values) | no | The turn whose model call is retried, for an agent step. |
| `delay` | [`durationMs`](events.md#shared-values) | yes | The delay before the attempt, in milliseconds. |
| `timer` | [`timerId`](events.md#shared-values) | yes | The retry timer. |

### `cancel-step`

End an activation as cancelled, and stop whatever is still executing for it.

Records [`step.cancelled`](events.md#stepcancelled). Example: [`cancel-step.yaml`](../examples/valid/command/cancel-step.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](events.md#shared-values) | yes | The activation the event is about. |
| `reason` | `run-cancelled` or `join` or `timeout` | yes | Why it was cancelled: the run was cancelled (`run-cancelled`), the join of the enclosing map or parallel step no longer needs it (`join`), or the enclosing step timed out (`timeout`). |

### `start-timer`

Start a timer for a length of time or for an instant. Exactly one of `duration` and `at` is present.

Records [`timer.started`](events.md#timerstarted). The engine fills in `fireAt`. Example: [`start-timer.yaml`](../examples/valid/command/start-timer.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `timer` | [`timerId`](events.md#shared-values) | yes | The timer. |
| `duration` | [`durationMs`](events.md#shared-values) | no | The length of the timer in milliseconds, when it was started with a length. |
| `at` | [`timestamp`](events.md#shared-values) | no | The instant the timer was started for, when it was started with an instant. |

### `cancel-timer`

Cancel a timer that has not fired.

Records [`timer.cancelled`](events.md#timercancelled). Example: [`cancel-timer.yaml`](../examples/valid/command/cancel-timer.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `timer` | [`timerId`](events.md#shared-values) | yes | The timer that was cancelled. |

### `call-model`

Send the conversation of an agent step so far to its model.

Records [`agent.model-call-requested`](events.md#agentmodel-call-requested). Example: [`call-model.yaml`](../examples/valid/command/call-model.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](events.md#shared-values) | yes | The agent step. |
| `turn` | [`turn`](events.md#shared-values) | yes | The turn the call begins. |
| `attempt` | [`attempt`](events.md#shared-values) | yes | The attempt of the model call. |
| `idempotencyKey` | [`idempotencyKey`](events.md#shared-values) | yes | The idempotency key of the call. |

### `call-tool`

Deliver the invocation of a skill that the model asked for to an executor.

Records [`agent.tool-call-requested`](events.md#agenttool-call-requested). Example: [`call-tool.yaml`](../examples/valid/command/call-tool.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](events.md#shared-values) | yes | The agent step. |
| `turn` | [`turn`](events.md#shared-values) | yes | The turn whose response asked for the call. |
| `index` | [`callIndex`](events.md#shared-values) | yes | The position of the call in that response. |
| `skill` | [`pin`](events.md#shared-values) | yes | The skill that is called, as pinned for the run. |
| `arguments` | any JSON value | yes | The input of the skill. Payload. |
| `idempotencyKey` | [`idempotencyKey`](events.md#shared-values) | yes | The idempotency key of the call. |

### `reject-tool-call`

Record that a tool call the model asked for is not made, with the error the model receives instead of a result.

Records [`agent.tool-call-failed`](events.md#agenttool-call-failed). Example: [`reject-tool-call.yaml`](../examples/valid/command/reject-tool-call.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](events.md#shared-values) | yes | The agent step. |
| `turn` | [`turn`](events.md#shared-values) | yes | The turn of the call. |
| `index` | [`callIndex`](events.md#shared-values) | yes | The position of the call. |
| `error` | [`error`](events.md#shared-values) | yes | Why the call failed. |

### `request-approval`

Ask a person to approve a tool call.

Records [`agent.approval-requested`](events.md#agentapproval-requested). Example: [`request-approval.yaml`](../examples/valid/command/request-approval.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](events.md#shared-values) | yes | The agent step. |
| `turn` | [`turn`](events.md#shared-values) | no | The turn of the tool call. |
| `index` | [`callIndex`](events.md#shared-values) | no | The position of the tool call. |
| `guardrail` | [`guardrail`](events.md#shared-values) | no | The guardrail, when the call is that of a guardrail. |
| `skill` | [`pin`](events.md#shared-values) | yes | The skill that would be called. |
| `effects` | [`effects`](events.md#shared-values) | yes | The effects of the skill that the policy requires an approval for. |
| `arguments` | any JSON value | yes | The input the skill would be called with. Payload. |

### `call-guardrail`

Deliver the invocation of a guardrail's skill, with the value it checks, to an executor.

Records [`agent.guardrail-requested`](events.md#agentguardrail-requested). Example: [`call-guardrail.yaml`](../examples/valid/command/call-guardrail.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](events.md#shared-values) | yes | The agent step. |
| `guardrail` | [`guardrail`](events.md#shared-values) | yes | The guardrail. |
| `skill` | [`pin`](events.md#shared-values) | yes | The skill of the guardrail, as pinned for the run. |
| `value` | any JSON value | yes | The value the guardrail checks: the input of the agent, or the output the model returned. Payload. |
| `idempotencyKey` | [`idempotencyKey`](events.md#shared-values) | yes | The idempotency key of the call. |

### `start-map`

Record the fan-out of a map step.

Records [`map.started`](events.md#mapstarted). Example: [`start-map.yaml`](../examples/valid/command/start-map.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](events.md#shared-values) | yes | The map step. |
| `items` | array | yes | The items, in the order of the list. Payload. |
| `concurrency` | integer | no | The most items that run at once. Absent when the step is unbounded. |

### `join-map`

Record the join of a map step.

Records [`map.joined`](events.md#mapjoined). Example: [`join-map.yaml`](../examples/valid/command/join-map.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](events.md#shared-values) | yes | The map step. |
| `completed` | [`count`](events.md#shared-values) | yes | How many items completed. |
| `failed` | [`count`](events.md#shared-values) | yes | How many items failed. |
| `cancelled` | [`count`](events.md#shared-values) | yes | How many items were cancelled or never started. |

### `start-parallel`

Record the fan-out of a parallel step.

Records [`parallel.started`](events.md#parallelstarted). Example: [`start-parallel.yaml`](../examples/valid/command/start-parallel.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](events.md#shared-values) | yes | The parallel step. |
| `branches` | [`branchNames`](events.md#shared-values) | yes | The branches, in ascending code-point order of their names. |

### `join-parallel`

Record the join of a parallel step.

Records [`parallel.joined`](events.md#paralleljoined). Example: [`join-parallel.yaml`](../examples/valid/command/join-parallel.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](events.md#shared-values) | yes | The parallel step. |
| `join` | `all` or `first` | yes | The join of the step. |
| `completed` | [`branchNames`](events.md#shared-values) | yes | The branches that completed. |
| `failed` | [`branchNames`](events.md#shared-values) | yes | The branches that failed. |
| `cancelled` | [`branchNames`](events.md#shared-values) | yes | The branches that were cancelled. |

### `start-subprocess`

Create a child run of the pinned process with the given input. For `sync`, report its end to this run.

Records [`subprocess.started`](events.md#subprocessstarted). `input` is not copied into the event: the child run records it in its own `run.started`. Example: [`start-subprocess.yaml`](../examples/valid/command/start-subprocess.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](events.md#shared-values) | yes | The subprocess step. |
| `attempt` | [`attempt`](events.md#shared-values) | yes | The attempt of the step. |
| `process` | [`pin`](events.md#shared-values) | yes | The process of the child run, as pinned for this run. |
| `mode` | `sync` or `detached` | yes | Whether the step waits for the child run (`sync`) or not (`detached`). |
| `runId` | [`runId`](events.md#shared-values) | yes | The identifier of the child run, chosen by the interpreter. |
| `input` | any JSON value | yes | The input of the child run, valid against the input type of its process. Payload. |

### `cancel-subprocess`

Ask for the child run of a synchronous subprocess step to be cancelled.

Records [`subprocess.cancel-requested`](events.md#subprocesscancel-requested). Example: [`cancel-subprocess.yaml`](../examples/valid/command/cancel-subprocess.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](events.md#shared-values) | yes | The subprocess step. |
| `attempt` | [`attempt`](events.md#shared-values) | yes | The attempt of the step. |
| `runId` | [`runId`](events.md#shared-values) | yes | The child run. |

### `create-human-task`

Create a task for people and make it visible to its assignees.

Records [`human-task.created`](events.md#human-taskcreated). Example: [`create-human-task.yaml`](../examples/valid/command/create-human-task.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](events.md#shared-values) | yes | The human step the task belongs to. It identifies the task. |
| `title` | string | yes | The title of the task, evaluated from the step's template. |
| `instructions` | string | no | What the assignees are asked to do, evaluated from the step's template, when the step has instructions. |
| `assignees` | [`principals`](events.md#shared-values) | yes | Who may claim and answer the task. |

### `mark-human-task-overdue`

Record that an open task passed its due time, and tell its assignees.

Records [`human-task.overdue`](events.md#human-taskoverdue). Example: [`mark-human-task-overdue.yaml`](../examples/valid/command/mark-human-task-overdue.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](events.md#shared-values) | yes | The human step the task belongs to. |

### `escalate-human-task`

Give an open task to further assignees.

Records [`human-task.escalated`](events.md#human-taskescalated). Example: [`escalate-human-task.yaml`](../examples/valid/command/escalate-human-task.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](events.md#shared-values) | yes | The human step the task belongs to. |
| `level` | integer | yes | The escalation level reached: 1, the one escalation a human step can have. |
| `assignees` | [`principals`](events.md#shared-values) | yes | Who may claim and answer the task from now on. |

### `time-out-human-task`

Close an open task whose timeout passed and that is not escalated.

Records [`human-task.timed-out`](events.md#human-tasktimed-out). Example: [`time-out-human-task.yaml`](../examples/valid/command/time-out-human-task.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](events.md#shared-values) | yes | The human step the task belongs to. |
| `level` | integer | yes | The escalation level whose timeout passed: 0 for the first, 1 after the escalation. |

### `cancel-human-task`

Withdraw an open task.

Records [`human-task.cancelled`](events.md#human-taskcancelled). Example: [`cancel-human-task.yaml`](../examples/valid/command/cancel-human-task.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `activation` | [`activation`](events.md#shared-values) | yes | The human step the task belongs to. |

### `complete-run`

End the run successfully with an output.

Records [`run.completed`](events.md#runcompleted). Example: [`complete-run.yaml`](../examples/valid/command/complete-run.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `output` | any JSON value | yes | The output of the run, valid against the output type of the process. Payload. |

### `fail-run`

End the run with a typed error.

Records [`run.failed`](events.md#runfailed). Example: [`fail-run.yaml`](../examples/valid/command/fail-run.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `error` | [`error`](events.md#shared-values) | yes | Why the run failed. |

### `cancel-run`

End the run as cancelled.

Records [`run.cancelled`](events.md#runcancelled). Example: [`cancel-run.yaml`](../examples/valid/command/cancel-run.yaml).

| Member | Value | Required | Meaning |
| --- | --- | --- | --- |
| `reason` | string | no | The reason given with the request, when there was one. |
