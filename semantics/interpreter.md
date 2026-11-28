# The interpreter

The interpreter is the part of an engine that decides what a run does next. It is a pure function

```text
decide(manifests, history) → commands
```

from the manifests pinned for a run and the run's [history](events.md) to a list of [commands](commands.md). The engine applies the commands, which records their events and acts on the world, and calls the interpreter again when the next fact from outside arrives. Because the interpreter reads nothing but its two inputs, every engine that implements this chapter makes the same decisions for the same run, a run can be resumed from its history alone, and a conformance case of the type `decide` ([conformance/README.md](../conformance/README.md#decide)) can state the exact commands an engine must return.

This chapter defines the contract and the rules that apply to every step: run start, entering a step, routing, retry, timeouts, failure and `onError`, suspension, cancellation and the end of a run. The rules for each kind of step are in [`steps/`](steps/), one file per kind.

The chapter is normative. The key words MUST, MUST NOT, REQUIRED, SHALL, SHALL NOT, SHOULD, SHOULD NOT, RECOMMENDED, NOT RECOMMENDED, MAY and OPTIONAL are to be interpreted as described in BCP 14 ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)) when, and only when, they appear in all capitals. Every rule has an identifier, such as `I-ROUTE-1`, that a conformance case cites in its `rules`; the scheme is in [the README of this directory](README.md#rule-identifiers). A rule that says "emit" binds the interpreter: it MUST emit exactly the commands the rule lists, in the order it lists them, and no others.

## Contents

- [The contract](#the-contract)
- [Reactions](#reactions)
- [The state of a run](#the-state-of-a-run)
- [Run start](#run-start)
- [Entering a step](#entering-a-step)
- [Routing](#routing)
- [The end of a scope instance](#the-end-of-a-scope-instance)
- [Failure and onError](#failure-and-onerror)
- [Retry](#retry)
- [Timeouts](#timeouts)
- [Suspension and resumption](#suspension-and-resumption)
- [Cancellation](#cancellation)
- [The end of a run](#the-end-of-a-run)
- [Which rules an event triggers](#which-rules-an-event-triggers)
- [The members of manifests the rules read](#the-members-of-manifests-the-rules-read)
- [Choices made](#choices-made)

## The contract

**I-DECIDE-1.** The interpreter is a function of two inputs: the **manifests**, which are the process named by the run's `run.started` and every manifest of its `pins`; and the **history** of the run. It returns a list of commands, which MAY be empty.

**I-DECIDE-2.** The interpreter MUST be deterministic: for equal manifests and equal histories it MUST return equal lists of commands — the same commands, with equal members, in the same order — on every engine, every time.

**I-DECIDE-3.** The interpreter MUST read nothing but its inputs. In particular it MUST NOT read a clock, a source of randomness, the network, a file, the environment variables or the locale of its host, or any state of the engine, and it MUST NOT read the `time` of an event or the members that the engine fills in when it applies a command (`fireAt`). Time enters a run only as `timer.fired`, and everything else from outside only as an [external event](events.md#the-history).

**I-DECIDE-4.** Where a rule goes through the members of a JSON object of a manifest — the branches of a parallel step, the assignments of a set step — it goes through them in ascending order of the code points of their names: the order in which the members are written has no meaning. Numbers are exact, as in the manifest ([Reading a manifest](../docs/manifests/common.md#reading-a-manifest)). An expression is evaluated as the [expression profile](../profiles/expression-cel.md#evaluation) defines, which is itself pure; validating a value against a type is validation by the [type profile](../profiles/json-schema-profile.md), and pure as well.

**I-DECIDE-5.** The interpreter finds a pinned manifest by its kind, name and version, as the pin gives them; it does not compute digests. An engine MUST give the interpreter, for each pin, the manifest whose content digest is the pinned digest, and no other manifest of that kind, name and version.

**I-DECIDE-6.** The interpreter MAY assume that the manifests pass static validation and that the history satisfies [events.md](events.md). For other inputs this chapter does not define the result, and an engine MUST NOT apply commands computed from them.

## Reactions

**I-REACT-1.** When the history is empty, or its last event carries `cause`, the interpreter MUST return the empty list. Otherwise the last event is an external event, the **trigger** of the call, and the interpreter returns the reaction to it. By [E-ORD-2](events.md#ordering), every earlier external event has already had its reaction applied.

**I-REACT-2.** The **reaction** to the trigger is computed with a queue of events that at first holds only the trigger. Until the queue is empty, the interpreter takes the first event from the queue and applies to it, in [the order given below](#which-rules-an-event-triggers), every rule that the event triggers and whose conditions hold. Each command a rule emits is given as `cause` the `sequence` of the event being reacted to and is appended to the result. Its event — the event that applying the command will record ([C-APPLY-2](commands.md#applying-commands)), with the sequence it will receive ([C-APPLY-1](commands.md#applying-commands)) — is appended to the end of the queue. The result is the list of all emitted commands, in the order they were emitted.

The interpreter therefore reacts to its own decisions within the same call: routing from a step that completes, the entry of the next step, the completion of a branch or a set step and the routing after it all happen in the reaction to the one external event that started the chain. The reaction ends where the run needs something from outside again. The members that the engine fills in are not known during the reaction, and no rule reads them.

**I-REACT-3.** The **current state** that a rule reads is the [state](#the-state-of-a-run) folded from the history followed by the events of the commands emitted so far in the call.

**I-REACT-4.** A rule that reacts to an external event applies only when the event is [effective](#the-state-of-a-run) (I-STATE-4). No rule applies once the current state contains a final event.

**I-REACT-5.** When, in one call, a rule would enter the same step in the same scope instance for the 1001st time ([I-ENTER-1](#entering-a-step)), the interpreter does not enter it. It empties the queue, emits [Cancel](#cancellation) for every active activation of the root scope instance, in the order of their first `step.scheduled`, with the reason `run-cancelled`, and then `fail-run` with an error of type `loop-limit-exceeded`. Nothing else is emitted in the call. This bounds every reaction: a loop of steps that wait for nothing would otherwise never end.

## The state of a run

The state is a fold over the history in the order of its sequence numbers. It consists of the parts below; each part is defined by the events that change it.

**I-STATE-1. The run.** The run is **running** from `run.started` until a final event, and has then **completed**, **failed** or been **cancelled**.

**I-STATE-2. Activations.** An activation exists from its first `step.scheduled`. Its **current attempt** is the attempt of its latest `step.scheduled`. It is **active** until it **ends**:

- it **completes** with the `step.completed` of its current attempt;
- it is **cancelled** with its `step.cancelled`;
- it **fails** with the `step.failed` of its current attempt, unless that failure is retried ([I-RETRY-2](#retry)); a retried activation stays active, waiting for its next attempt.

The **outcome** of an activation that ended is its output, its error, or its cancellation.

**I-STATE-3. Scope instances.** The root scope instance of a run is running until the run ends. The scope instance of an item of a map activation, or of a branch of a parallel activation, is running from the entry of its first step until it **completes** or **fails** ([The end of a scope instance](#the-end-of-a-scope-instance)), or is **cancelled** when an activation in it is cancelled. Because a scope instance enters exactly one step at a time — the start step, then one target after each step that ends — it has at most one active activation at any time.

**I-STATE-4. Effective events.** An external event is **effective** when what it is about was still outstanding in the state before it:

| Event | Effective when, in the state before the event |
| --- | --- |
| `run.cancel-requested` | the run is running |
| `step.completed`, `step.failed` from an executor | the activation is active, the attempt is its current attempt, and the attempt has not failed |
| `timer.fired` | the timer is running: started by `timer.started` or `step.retry-scheduled`, and neither fired nor cancelled |
| `signal.received` | the run is running |
| `human-task.answered` | the task is open and its activation is active |
| `agent.model-call-completed`, `agent.model-call-failed` | the activation is active, and the call of that turn and attempt was requested and has no result |
| `agent.tool-call-completed`, `agent.tool-call-failed` | the activation is active, and the tool call was requested with `agent.tool-call-requested` and has no result |
| `agent.approval-granted`, `agent.approval-denied` | the activation is active, and the approval was requested and is not decided |
| `subprocess.completed`, `subprocess.failed` | the activation is active, the attempt is its current attempt, and its child run was started and neither has a result nor was asked to cancel |

An external event that is not effective is **stale**: it stays in the history as a record and changes nothing else. `run.started` is effective; `step.started`, `human-task.claimed` and `human-task.delegated` change no part of the state that a rule reads.

**I-STATE-5. Timers.** A timer is **running** from its `timer.started`, or the `step.retry-scheduled` that starts it, until its `timer.fired` or `timer.cancelled`. The running timers of an activation are those whose identifier begins with the activation and `/`, but not with a frame of an inner activation.

**I-STATE-6. Tasks.** The task of a human activation is **open** from its `human-task.created` until its `human-task.answered`, `human-task.timed-out` or `human-task.cancelled`.

**I-STATE-7. Child runs.** The child run of an attempt of a synchronous subprocess step is **running** from its `subprocess.started` until its `subprocess.completed`, `subprocess.failed` or `subprocess.cancel-requested`.

**I-STATE-8. The values of the scopes.** An expression of a step is evaluated with these values ([Scopes](../profiles/expression-cel.md#scopes)):

- `input` is the `input` of `run.started`.
- `trigger` is the `context` of the `trigger` of `run.started`.
- `state` is the **state of the run**: the initial state ([I-RUN-5](#run-start)), replaced by the `state` of every `step.completed` that has one, in the order of the history.
- `steps` has, for an expression evaluated in a scope instance *X*, an entry for each step *s* that has a completed activation in *X* or in a scope instance that encloses *X*. Its `output` is the output of the latest completed activation of *s* in the nearest of these scope instances, searching *X* first and then outwards.
- `item`, inside the scope instance of an item of a map activation, is the item of the map's `map.started` at the index of that scope instance, for the innermost such scope instance.

## Run start

**I-RUN-1.** Before it creates a run, an engine MUST resolve every manifest reference that the run can reach — the skills and agents its steps use, the processes its subprocess steps call, the skills its agents may call, and, transitively, every reference of every manifest so reached — each to one version, by the packages and the lockfile of the environment. It records each resolution, with the content digest of the manifest it resolved to, in the `pins` of `run.started`. It MUST validate the input against the input type of the process, and MUST NOT create the run when the input is not valid.

**I-RUN-2.** A run MUST use the pinned manifests and no others for its whole life. A reference that a pinned manifest makes is resolved through the pins: to the resolution with that reference and the kind its position requires. A run is never resolved again: a new release, or a channel that moves, does not change a run in progress.

**I-RUN-3.** A child run is not resolved anew: its pins are the resolutions of its parent's pins that its process reaches ([C-APPLY-9](commands.md#child-runs)).

**I-RUN-4.** On `run.started`: enter the start step of the process in the root scope instance.

**I-RUN-5.** The **initial state** of a run is the `default` of the root of the process's state type, when it has one, and otherwise the empty object.

## Entering a step

**I-ENTER-1.** To **enter** a step *s* in a scope instance *X*, the interpreter forms the activation of *s* in *X* ([E-ID-4](events.md#identifiers)) — the frames of *X*, then *s*, `#` and the visit — and emits the **entry** of the kind of *s*, as the chapter of the kind defines it. Every entry begins with `schedule-step` for attempt 1 with the activation and the kind.

**I-ENTER-2.** For a step that uses a skill, an agent or a process, `uses` is the pin of the manifest its reference resolves to ([I-RUN-2](#run-start)). The input of the step is its input mapping evaluated in *X*. When the evaluation fails, the entry is `schedule-step` without `input`, then `fail-step` for attempt 1 with an error of type `expression-error` whose `details` has the `code` of the evaluation error. When the input is not valid against the input type of the manifest it is given to, the entry is `schedule-step` with the `input`, then `fail-step` with `input-invalid`. In both cases `schedule-step` has no `invocation`, and nothing is delivered.

**I-ENTER-3.** For a step whose kind has a timeout ([I-TIMEOUT-1](#timeouts)) and that gives one, other than a `human` step, whose timeout is the deadline of its task ([I-HUMAN-1](steps/human.md)), the entry includes `start-timer` for the timer `<activation>/timeout-1` with the timeout as its `duration`, right after `schedule-step`, unless the entry fails or completes the step at once.

## Routing

**I-ROUTE-1.** On an effective `step.completed` of an activation *A* of a step *s* in a scope instance *X*, where *s* is not an `end` step: emit `cancel-timer` for every running timer of *A*, in the order in which they were started; then enter the **target** in *X*. The target is the `next` of the event when it has one, which is the case for a branch step, and otherwise the `next` of *s*.

The completion of an `end` step ends its scope instance instead ([I-END-3](steps/end.md)).

## The end of a scope instance

**I-SCOPE-1.** When a scope instance *X* **completes** with an output *o*:

- if *X* is the root scope instance: validate *o* against the output type of the process; when it is valid, emit `complete-run` with *o* as its `output`, and otherwise `fail-run` with an error of type `output-invalid`;
- if *X* is an item of a map activation: apply [I-MAP-3](steps/map.md);
- if *X* is a branch of a parallel activation: apply [I-PARALLEL-2](steps/parallel.md).

**I-SCOPE-2.** When a scope instance *X* **fails** with an error *e*:

- if *X* is the root scope instance: emit `fail-run` with *e*;
- if *X* is an item of a map activation: apply [I-MAP-4](steps/map.md);
- if *X* is a branch of a parallel activation: apply [I-PARALLEL-3](steps/parallel.md).

When the root scope instance ends, no activation of the run is active: its one active activation has just ended (I-STATE-3), and a map or parallel step ends only after its join.

## Failure and onError

**I-ERROR-1.** On an effective `step.failed` of the current attempt *n* of an activation *A* of a step *s* in a scope instance *X*, where *s* is not an `end` step: emit `cancel-timer` for every running timer of *A*, in the order in which they were started. Then, when the failure is retried ([I-RETRY-2](#retry)), apply [I-RETRY-3](#retry). Otherwise the failure is **final** and *s*'s `onError` decides:

- when `onError` routes to a step *t*: enter *t* in *X*;
- when `onError` fails with a typed error: *X* fails ([I-SCOPE-2](#the-end-of-a-scope-instance)) with an error whose `type` and `message` are those `onError` gives and whose `details` has the member `error`, the error of the step;
- when *s* has no `onError`: *X* fails with the error of the step.

The failure of an `end` step ends its scope instance instead ([I-END-4](steps/end.md)).

**I-ERROR-2.** An activation that failed has no output. After a handled failure, `steps.<s>` keeps the output of the latest completed activation of *s*, if there is one; the error itself is not a value of a scope.

## Retry

**I-RETRY-1.** The attempts of `skill` steps and of synchronous `subprocess` steps are retried, and so are the model calls of `agent` steps ([I-AGENT-5](steps/agent.md)). No other failure is retried.

**I-RETRY-2.** A failed attempt *n* with an error *e* is **retried** when the step has a retry policy, *n* is less than its maximum number of attempts, and *e* is retryable. *e* is retryable when its type is one of the retryable error types the policy lists; when the policy lists none, when its type is a core error type marked "retried by default" in [the table of core error types](events.md#errors), or is not a core error type. A step without a retry policy makes one attempt.

**I-RETRY-3.** When attempt *n* is retried, emit `schedule-retry` for attempt *n* + 1 with the timer `<activation>/retry-<n+1>` and the delay *d*(*n*). With a backoff that has the initial delay *i*, the multiplier *m* and the maximum delay *x*, *d*(*n*) is *i* × *m*<sup>*n*−1</sup>, or *x* when that is greater, computed exactly and rounded down to a whole number of milliseconds; *m* is 1 when the backoff gives none, and there is no maximum when it gives none. Without a backoff, *d*(*n*) is 0.

**I-RETRY-4.** On an effective `timer.fired` of the timer `<activation>/retry-<k>` of an activation *A* of a skill or subprocess step: emit `schedule-step` for attempt *k* with the `kind`, `uses`, `input` and `invocation` of the first attempt; then, when the step has a timeout, `start-timer` for `<activation>/timeout-<k>`; then, for a subprocess step, the `start-subprocess` of [I-SUB-4](steps/subprocess.md). The input is not evaluated again: every attempt sends the input of the first.

## Timeouts

**I-TIMEOUT-1.** A timeout bounds:

| Kind | What the timeout bounds |
| --- | --- |
| `skill` | each attempt, from its `step.scheduled` |
| `subprocess`, synchronous | each attempt, from its `step.scheduled` |
| `agent`, `map`, `parallel` | the activation as a whole |
| `wait` on a signal or a condition | the activation as a whole |
| `human` | the task: its first deadline ([I-HUMAN-1](steps/human.md)) |

No other kind has a timeout. The timer of a timeout is `<activation>/timeout-<n>` for attempt *n*; for the kinds that make one attempt, *n* is 1.

**I-TIMEOUT-2.** On an effective `timer.fired` of the timer `<activation>/timeout-<n>`: the attempt *n* fails with an error of type `timeout`, as the chapter of the kind says: [I-SKILL-4](steps/skill.md), [I-AGENT-10](steps/agent.md), [I-MAP-6](steps/map.md), [I-PARALLEL-5](steps/parallel.md), [I-SUB-5](steps/subprocess.md), [I-WAIT-9](steps/wait.md). The engine stops what still executes ([C-APPLY-6](commands.md#applying-commands)). A `timeout` failure is then retried or handled like any other ([I-ERROR-1](#failure-and-onerror)).

## Suspension and resumption

A run is **suspended** when it is running and the reaction to its last external event has ended: every active activation waits for something from outside — a result, a timer, a signal, an answer, an approval, a child run.

**I-SUSPEND-1.** A suspended run MUST NOT depend on a process, a thread or memory of the engine staying alive. The history, and the invocations, timers and tasks it keeps outstanding ([C-APPLY-8](commands.md#delivering-and-keeping-invocations)), are all that a suspended run consists of; an engine MAY unload it completely.

**I-SUSPEND-2.** A run resumes with the reaction to the external event that ends a wait. The interpreter computes the state from the history alone ([I-DECIDE-3](#the-contract)), so a run resumes in the same way after the engine restarted, on another machine, or on another conforming engine.

## Cancellation

**I-CANCEL-1.** To **Cancel** an activation *A* with a reason:

1. Cancel every active activation in the scope instances of *A* — the items of a map activation, the branches of a parallel activation — in the order of their first `step.scheduled`, with the same reason.
2. Emit `cancel-timer` for every running timer of *A*, in the order in which they were started.
3. When *A* has an open task, emit `cancel-human-task`; when *A* has a running child run, emit `cancel-subprocess` for it.
4. Emit `cancel-step` for *A* with the reason.

An agent activation's outstanding model calls, tool calls and approvals end with it; the engine abandons them ([C-APPLY-6](commands.md#applying-commands)).

**I-CANCEL-2.** On an effective `run.cancel-requested`: Cancel every active activation of the root scope instance with the reason `run-cancelled`; then emit `cancel-run`, with the `reason` of the request when it has one.

**I-CANCEL-3.** A detached child run is independent of its parent: it is not cancelled when its parent is cancelled or ends.

## The end of a run

**I-FINAL-1.** A run ends with exactly one of `complete-run`, `fail-run` and `cancel-run`. The interpreter emits `complete-run` and `fail-run` only by [I-SCOPE-1](#the-end-of-a-scope-instance), [I-SCOPE-2](#the-end-of-a-scope-instance) and [I-REACT-5](#reactions), and `cancel-run` only by [I-CANCEL-2](#cancellation). After a final event the interpreter emits nothing ([I-REACT-1](#reactions), [I-REACT-4](#reactions)).

## Which rules an event triggers

The rules that an event triggers are applied in this order. An event that the table does not list, or lists with "—", triggers no rule.

| Event | Rules, in order |
| --- | --- |
| `run.started` | [I-RUN-4](#run-start) |
| `run.cancel-requested` | [I-CANCEL-2](#cancellation) |
| `step.completed` | [I-END-3](steps/end.md) for an `end` step, [I-ROUTE-1](#routing) for every other kind; then [I-WAIT-8](steps/wait.md) |
| `step.failed` | [I-END-4](steps/end.md) for an `end` step, [I-ERROR-1](#failure-and-onerror) for every other kind |
| `timer.fired` of `…/timeout-<n>` | the timeout rule of the kind ([I-TIMEOUT-2](#timeouts)) |
| `timer.fired` of `…/retry-<n>` | [I-RETRY-4](#retry) |
| `timer.fired` of `…/model-<t>/retry-<n>` | [I-AGENT-6](steps/agent.md) |
| `timer.fired` of `…/wait` | [I-WAIT-3](steps/wait.md) |
| `timer.fired` of `…/deadline-<level>` | [I-HUMAN-3](steps/human.md) |
| `signal.received` | [I-WAIT-6](steps/wait.md) |
| `human-task.answered` | [I-HUMAN-2](steps/human.md) |
| `agent.model-call-completed` | [I-AGENT-3](steps/agent.md) |
| `agent.model-call-failed` | [I-AGENT-5](steps/agent.md) |
| `agent.tool-call-completed`, `agent.tool-call-failed` recorded from outside | [I-AGENT-8](steps/agent.md) |
| `agent.approval-granted` | [I-AGENT-7](steps/agent.md) |
| `agent.approval-denied` | [I-AGENT-8](steps/agent.md) |
| `subprocess.completed` | [I-SUB-2](steps/subprocess.md) |
| `subprocess.failed` | [I-SUB-3](steps/subprocess.md) |
| every other event | — |

## The members of manifests the rules read

The rules read these members of the manifests, as the chapters on the kinds define them.

| Of | Members |
| --- | --- |
| a process | `input`, `output` and `state`, its types; `start`, the identifier of its first step; `steps`, its steps by identifier |
| every step | `kind`; `next`, the step that follows, for every kind except `branch` and `end` |
| a `skill`, `agent` or `subprocess` step | `uses`, the reference of what it uses; `with`, its input mapping |
| a step that is retried | `retry`: `maxAttempts`, `backoff` with `initialDelay`, `multiplier` and `maxDelay`, and `retryOn`, the retryable error types |
| a step that has a timeout | `timeout`, a duration greater than zero |
| a step with an error handler | `onError`: either `next`, a step to route to, or `fail`, with the `error` type and the `message` of the error to fail with |
| a `branch` step | `cases`, each with a condition `when` and a `next`; `default` |
| a `map` step | `items`, an expression for the list; `concurrency`, or `unbounded: true`; `start` and `steps`, its sub-graph; `join`, `all` or `all-settled` |
| a `parallel` step | `branches`, a map from a branch name to a sub-graph with `start` and `steps`; `join`, `all`, `any` or `all-settled` |
| a `subprocess` step | `mode`, `sync` or `detached` |
| a `wait` step | exactly one of `duration`, `until` (an instant), `signal` (with `name` and an optional payload `type`) and `condition` |
| a `human` step | `title`; `form`, the type of the answer; `assignees`; `timeout` or `due`, the first deadline; `escalations`, each with `assignees` and a `timeout` |
| a `set` step | `assign`, a map from a member of the state to an expression |
| an `end` step | `output`, or `fail` with `error`, `message` and optional `details` |
| a skill | `input`, `output`, `effects` |
| an agent | `input`, `output`, `instructions`, `skills`; `policy` with `maxTurns`, `budget` (`tokens` and `cost`) and `approvals`, each naming an `effect` |

## Choices made

The questions below were left open by the requirements this chapter implements. Each entry gives the choice and the reason for it.

1. **One reaction per external event, run to its end.** The interpreter reacts to the last event when it is external, and to everything its own commands record, within one call ([I-REACT-2](#reactions)); the engine serialises external events ([E-ORD-2](events.md#ordering)). Every reaction then reads a state that no later fact has changed, the order of the history is the order of the decisions, and a conformance case can give one external event and expect every command it leads to.
2. **Every decision is a command, and every command records one event.** Completing a branch or set step, the joins of map and parallel steps and the end of the run are commands like delivering an invocation ([commands.md](commands.md#what-a-command-is)). The history alone then explains every step a run took, and there is one mechanism instead of two.
3. **`cause` on commands and on the events they record.** It says which event each decision reacts to, and it distinguishes the events the interpreter decided from the external ones, which [I-REACT-1](#reactions) relies on.
4. **The idempotency key leaves out the attempt** ([E-KEY-2](events.md#the-idempotency-key)). A retry follows a failure whose effect is unknown, so it must be recognisable as the same operation; the attempt is delivered beside the key for a skill that wants to tell attempts apart.
5. **Child runs have identifiers the interpreter computes** ([E-ID-2](events.md#identifiers)). A detached subprocess step can then complete with the identifier of its child in the same reaction, without a round trip to the engine.
6. **What a timeout bounds** ([I-TIMEOUT-1](#timeouts)). Each attempt for skill and subprocess steps, so that a retry gets a full timeout; the whole activation for agent, map, parallel and wait steps, which are not retried; the first deadline of the task for a human step.
7. **What is retried** ([I-RETRY-1](#retry)). Attempts of skill and synchronous subprocess steps, and the model calls of agent steps; an agent step is never retried as a whole, so that a retry does not repeat completed tool calls. A failed tool call is given to the model as its result, and the model decides what to do about it.
8. **Errors retried by default** ([I-RETRY-2](#retry)). `timeout`, `unavailable` and `execution-failed`, and every error type a skill defines; not the errors that a second attempt with the same input cannot change, such as `input-invalid` or `expression-error`.
9. **A deterministic backoff without jitter** ([I-RETRY-3](#retry)). The interpreter cannot draw random numbers. Jitter, if it is added later, can be chosen by the engine and recorded in `step.retry-scheduled`.
10. **A retry sends the input of the first attempt** ([I-RETRY-4](#retry)). The state can change between attempts, through other branches; a retry that sent another input would not be the same operation that its idempotency key names.
11. **Who validates what.** The interpreter validates every input it evaluates and every output it receives as data — the output of a model, of a run — because it can do so purely; the engine validates the outputs of skills and the answers of people before it records them ([E-HIST-8](events.md#the-history)), so that an invalid result is reported where it arises.
12. **Signals wait to be consumed** ([I-WAIT-5](steps/wait.md)). A signal that arrives before the run reaches its wait step stays available, and each signal is consumed by at most one wait step, the earliest scheduled. Otherwise a sender would race the run.
13. **Condition waits are re-evaluated after every step that completes** ([I-WAIT-8](steps/wait.md)). Only a completed step changes the values a condition reads. There is no detection of a condition that can never become true; the step's timeout bounds the wait.
14. **`end` and `onError` inside a sub-graph end the item or the branch, not the run.** The failure then reaches the run through the join of the map or parallel step, which can tolerate it (`all-settled`) or handle it with its own `onError`.
15. **Join rules.** A map step joins with `all` or `all-settled`, a parallel step with `all`, `any` or `all-settled`. `all` stops at the first failure and cancels what still runs, so that a doomed fan-out does not keep spending.
16. **Escalation of a task.** Escalations are an ordered list, each with its assignees and its own timeout; an escalation replaces the assignees and clears the claim, and after the last deadline the step fails with `task-timed-out`, which `onError` can route.
17. **Cancellation is immediate** ([I-CANCEL-2](#cancellation)). The run is cancelled in the reaction to the request; the engine stops executors as far as it can, and results that arrive later have no effect. A detached child is not cancelled with its parent, because it was started not to depend on it.
18. **A loop limit of 1000 entries of one step in one call** ([I-REACT-5](#reactions)). A loop through steps that wait for nothing would make a reaction endless. The limit counts within one call only, so a loop that waits for something in each round is not limited.
19. **The initial state** is the `default` of the state type, or the empty object ([I-RUN-5](#run-start)), so that a process states its initial state where it states its type.
20. **A set step assigns members of the state, all at once** ([I-SET-1](steps/set.md)). Every expression reads the state before the step, so the order in which the assignments are written does not matter.
21. **The turns of an agent.** A turn is one model call. A response that asks for tools in the last turn the policy allows fails the step at once, because the results of those tools could never reach the model. A budget is checked after every model call, and tokens count what the model read and wrote.
22. **A tool the agent may not call, or arguments that are not valid, are reported to the model** ([I-AGENT-4](steps/agent.md)), as errors in place of the result. A model that misnames a tool can then correct itself.
23. **The interpreter does not compute digests** ([I-DECIDE-5](#the-contract)). It finds pinned manifests by kind, name and version, and the engine guarantees that they are the pinned content.
24. **Payloads that are not captured** stay available to the interpreter until the run ends and are never exposed beyond it ([E-RED-2](events.md#payloads-secrets-and-redaction)). A run in progress cannot be continued without them.
25. **The error of a handled failure is not a value of a scope** ([I-ERROR-2](#failure-and-onerror)). The scope `steps` holds outputs; how a handler reads the error it handles is left to a later version.
