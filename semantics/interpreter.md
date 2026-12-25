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

**I-DECIDE-1.** The interpreter is a function of two inputs: the **manifests**, which are the process named by the run's `run.started` and every manifest of its `pins`, each with the name of the package that holds it; and the **history** of the run. It returns a list of commands, which MAY be empty.

**I-DECIDE-2.** The interpreter MUST be deterministic: for equal manifests and equal histories it MUST return equal lists of commands — the same commands, with equal members, in the same order — on every engine, every time.

**I-DECIDE-3.** The interpreter MUST read nothing but its inputs. In particular it MUST NOT read a clock, a source of randomness, the network, a file, the environment variables or the locale of its host, or any state of the engine, and it MUST NOT read the `time` of an event or the members that the engine fills in when it applies a command (`fireAt`). Time enters a run only as `timer.fired`, and everything else from outside only as an [external event](events.md#the-history).

**I-DECIDE-4.** Where a rule goes through the members of a JSON object of a manifest — the branches of a parallel step, the assignments of a set step — it goes through them in ascending order of the code points of their names: the order in which the members are written has no meaning. A value that holds expressions is evaluated in one order: the members of an object in ascending code-point order of their names, the items of a list in their order, each with everything inside it before the next, and the expressions of a template from left to right. Where a rule evaluates several members, it evaluates them in the order in which it names them. The first evaluation that fails ends the evaluation and gives the error. Numbers are exact, as in the manifest ([Reading a manifest](../docs/manifests/common.md#reading-a-manifest)). An expression is evaluated as the [expression profile](../profiles/expression-cel.md#evaluation) defines, which is itself pure; validating a value against a type is validation by the [type profile](../profiles/json-schema-profile.md), and pure as well.

**I-DECIDE-5.** The interpreter finds a pinned manifest by its kind, package, name and version, as the pin gives them; it does not compute digests. An engine MUST give the interpreter, for each pin, the manifest of that package whose content digest is the pinned digest, and no other manifest of that kind, package, name and version.

**I-DECIDE-6.** The interpreter MAY assume that the manifests pass static validation and that the history satisfies [events.md](events.md). For other inputs this chapter does not define the result, and an engine MUST NOT apply commands computed from them.

In a [shadow run](host/rollouts.md#shadow-runs), whose `run.started` has `shadow`, the rules of the step kinds that would deliver an invocation of a skill with a suppressed effect, create a task or request an approval give way to [H-ROLL-12](host/rollouts.md#suppressed-effects), which says what the interpreter emits instead.

**I-DECIDE-7.** The checks against types that the rules make at run time — of the input of a step ([I-ENTER-2](#entering-a-step)), of the output of the process ([I-SCOPE-1](#the-end-of-a-scope-instance)), of a state ([I-RUN-5](#run-start), [I-SET-1](steps/set.md)), of the output of a model ([I-AGENT-3](steps/agent.md)) — MUST be made in every case, whatever static validation proved. Static validation proves every edge of a process assignable ([PGV021](../docs/validation.md#pgv021)), and an expression cannot read a value whose schema has no type, such as the output of a wait on a signal without a payload type ([`PGX217`](../profiles/expression-cel.md#codes)). For a process that passes static validation the checks therefore fail only for values that are not typed before the run: an evaluated assignee ([I-HUMAN-1](steps/human.md)), the output of a model, and the arguments of a tool call ([I-AGENT-4](steps/agent.md)). The conformance cases exercise the failures of these.

**I-DECIDE-8.** The `title` and the `instructions` of a task and the `message` of a typed failure are texts, whose value may be a template or one whole value. A whole value that is a string is the text itself; a number or a boolean is written exactly as a [template](../profiles/expression-cel.md#embedding-in-manifests) writes it: an `int` as by `string(int)`, a `bool` as by `string(bool)` and a `double` as by `string(double)` ([Conversions](../profiles/expression-cel.md#conversions)), so that `${ 0.1 + 0.2 }` gives the text `0.30000000000000004`. Static validation admits no other type there ([PGV023](../docs/validation.md#pgv023)). Some texts that a rule evaluates or copies go into a member of a command whose length the schema bounds: the `message` of an error (1 to 4096 characters), the `title` (1 to 4096) and the `instructions` (1 to 16384) of a task. A text longer than its bound is cut to its first characters, as many as the bound allows. An empty `message` or `instructions` is left out, as if the manifest had not given it; an empty `title`, which a task cannot be without, fails the step ([I-HUMAN-1](steps/human.md)). Characters are Unicode code points. Every other bounded text that a command carries comes from an event or a manifest whose schema has the same bound — the `reason` of a cancellation or of a refused approval, the error that an event brings — and is copied unchanged; that an event an engine records from outside is within its bounds is the duty of the engine ([E-HIST-1](events.md#the-history)).

## Reactions

**I-REACT-1.** When the history is empty, or its last event carries `cause`, the interpreter MUST return the empty list. Otherwise the last event is an external event, the **trigger** of the call, and the interpreter returns the reaction to it. By [E-ORD-2](events.md#ordering), every earlier external event has already had its reaction applied.

**I-REACT-2.** The **reaction** to the trigger is computed with a queue of events that at first holds only the trigger. Until the queue is empty, the interpreter takes the first event from the queue and applies to it, in [the order given below](#which-rules-an-event-triggers), every rule that the event triggers and whose conditions hold. Each command a rule emits is given as `cause` the `sequence` of the event being reacted to and is appended to the result. Its event — the event that applying the command will record ([C-APPLY-2](commands.md#applying-commands)), with the sequence it will receive ([C-APPLY-1](commands.md#applying-commands)) — is appended to the end of the queue. The result is the list of all emitted commands, in the order they were emitted.

The interpreter therefore reacts to its own decisions within the same call: routing from a step that completes, the entry of the next step, the completion of a branch or a set step and the routing after it all happen in the reaction to the one external event that started the chain. The reaction ends where the run needs something from outside again. The members that the engine fills in are not known during the reaction, and no rule reads them.

**I-REACT-3.** The **current state** that a rule reads is the [state](#the-state-of-a-run) folded from the history followed by the events of the commands emitted so far in the call. The end of the scope instance of an item or a branch is the one part of the state that also depends on which of these events have been reacted to ([I-STATE-3](#the-state-of-a-run)).

**I-REACT-4.** A rule that reacts to an external event applies only when the event is [effective](#the-state-of-a-run) (I-STATE-4). Effectiveness is a property of external events only: an event that a command of the interpreter records, which carries `cause`, is always reacted to by the rules it triggers. No rule applies once the current state contains a final event.

**I-REACT-5.** When, in one call, a rule would enter the same step in the same scope instance for the 1001st time ([I-ENTER-1](#entering-a-step)), the interpreter does not enter it and **stops the call** with the error type `loop-limit-exceeded`. To stop the call with an error type *t*, the interpreter keeps every command emitted so far in the call in the result, in its order, and empties the queue; it then appends [Cancel](#cancellation) of every active activation of the root scope instance, in the order of their first `step.scheduled`, with the reason `run-cancelled`, and then `fail-run` with an error of type *t* ([I-ERROR-3](#failure-and-onerror)). Nothing else is emitted in the call. This bounds every reaction: a loop of steps that wait for nothing would otherwise never end.

**I-REACT-6.** When a rule would emit a command that carries an activation, a timer identifier or an idempotency key longer than its bound ([E-ID-10](events.md#identifiers)), the interpreter does not emit that command and stops the call (I-REACT-5) with the error type `limit-exceeded`. The identifier of a child run is not such an identifier: a child run whose identifier would be too long fails its subprocess step instead ([I-SUB-1](steps/subprocess.md)).

## The state of a run

The state is a fold over the history in the order of its sequence numbers. It consists of the parts below; each part is defined by the events that change it.

**I-STATE-1. The run.** The run is **running** from `run.started` until a final event, and has then **completed**, **failed** or been **cancelled**.

**I-STATE-2. Activations.** An activation exists from its first `step.scheduled`. Its **current attempt** is the attempt of its latest `step.scheduled`. It is **active** until it **ends**:

- it **completes** with the `step.completed` of its current attempt;
- it is **cancelled** with its `step.cancelled`;
- it **fails** with the `step.failed` of its current attempt, unless that failure is retried ([I-RETRY-2](#retry)); a retried activation stays active, waiting for its next attempt.

The **outcome** of an activation that ended is its output, its error, or its cancellation.

**I-STATE-3. Scope instances.** The root scope instance of a run is running until the run ends. The scope instance of an item of a map activation, or of a branch of a parallel activation, is **running** from the entry of its first step until the interpreter reacts to the event that ends it: it then **completes** ([I-END-3](steps/end.md)) or **fails** ([I-END-4](steps/end.md), or [I-ERROR-1](#failure-and-onerror) when that rule makes it fail). While that event is still in the queue, the scope instance is running, although it has no active activation. A scope instance that is running when the map or parallel activation that holds it ends, or when a scope instance that encloses it is cancelled, is **cancelled**. Nothing is queued between two calls, so there the state is a fold of the history alone. Because a scope instance enters exactly one step at a time — the start step, then one target after each step that ends — it has at most one active activation at any time.

**I-STATE-4. Effective events.** An external event is **effective** when what it is about was still outstanding in the state before it. Only external events are effective or stale; an event that a command recorded is neither (I-REACT-4):

| Event | Effective when, in the state before the event |
| --- | --- |
| `run.cancel-requested` | the run is running |
| `step.completed`, `step.failed` from an executor | the activation is active, the attempt is its current attempt, and the attempt has not failed |
| `timer.fired` | the timer is running: started by `timer.started` or `step.retry-scheduled`, and neither fired nor cancelled |
| `signal.received` | the run is running |
| `human-task.answered` | the task is open and its activation is active |
| `agent.model-call-completed`, `agent.model-call-failed` | the activation is active, and the call of that turn and attempt was requested and has no result |
| `agent.tool-call-completed`, `agent.tool-call-failed` | the activation is active, and the tool call was requested with `agent.tool-call-requested` and has no result |
| `agent.guardrail-completed`, `agent.guardrail-failed` | the activation is active, and the guardrail was requested with `agent.guardrail-requested` and has no result |
| `agent.approval-granted`, `agent.approval-denied` | the activation is active, and the approval was requested and is not decided |
| `subprocess.completed`, `subprocess.failed` | the activation is active, the attempt is its current attempt, and its child run was started and neither has a result nor was asked to cancel |

An external event that is not effective is **stale**: it stays in the history as a record and changes nothing else. `run.started` is effective; `step.started`, `human-task.claimed` and `human-task.delegated` change no part of the state that a rule reads.

**I-STATE-5. Timers.** A timer is **running** from its `timer.started`, or the `step.retry-scheduled` that starts it, until its `timer.fired` or `timer.cancelled`. The running timers of an activation are those whose identifier begins with the activation and `/`, but not with a frame of an inner activation.

**I-STATE-6. Tasks.** The task of a human activation is **open** from its `human-task.created` until its `human-task.answered`, `human-task.timed-out` or `human-task.cancelled`.

**I-STATE-7. Child runs.** The child run of an attempt of a synchronous subprocess step is **running** from its `subprocess.started` until its `subprocess.completed`, `subprocess.failed` or `subprocess.cancel-requested`.

**I-STATE-8. The values of the scopes.** An expression of a step is evaluated with these values ([Scopes](../profiles/expression-cel.md#scopes)):

- `input` is the `input` of `run.started`.
- `state`, in a process that has a state type, is the **state of the run**: the initial state ([I-RUN-5](#run-start)), replaced by the `state` of every `step.completed` that has one, in the order of the history. A process without a state type has no state.
- `steps` has, for an expression evaluated in a scope instance *X*, an entry for each step *s* that has an activation in *X* or in a scope instance that encloses *X* that completed with an output or failed finally. The entry is taken from the latest such activation of *s* in the nearest of these scope instances, searching *X* first and then outwards: `{"output": …}` when it completed with an output, and `{"error": …}`, its typed error with the members `type`, `message` and `payload`, when it failed. A step that completes without an output, a `branch` or a `set` step, has no entry. The static rules make sure that an expression reads `steps.<s>.error` only where the run arrives through the `onError` of *s*.
- inside the scope instance of an item of a map activation, the scope named by the map step's `as`, by default `item`, is the item of the map's `map.started` at the index of that scope instance.

There is no scope `trigger` in a process ([The variables](../docs/validation.md#the-variables)): what a trigger gives a run is its `input`, and no rule reads the `trigger` of `run.started`.

## Run start

**I-RUN-1.** Before it creates a run, an engine MUST resolve every manifest reference that the run can reach — the skills and agents its steps use, the processes its subprocess steps call, the skills its agents may call, and, transitively, every reference of every manifest so reached — each to one version, by the packages and the lockfile of the environment. It records the process, with the package that holds it, in the `process` of `run.started`, and each resolution in its `pins`: the package whose manifest wrote the reference (`from`), the reference as written and the kind its position requires, and the `package`, name, version and content digest of the manifest it resolved to. A reference resolves among the manifests that its package can see ([Exports and resolution of references](../docs/manifests/package.md#exports-and-resolution-of-references)), so the resolution depends on the package that writes it and not on the manifest: every manifest of one package that writes the same reference in a position of the same kind shares one resolution, and the same reference written in two packages has a resolution for each, which can differ, for example when each package resolves it to a private manifest of its own. A run therefore has at most one resolution for each `from`, reference and kind. A dependency graph holds exactly one version of each package ([Dependencies](../docs/manifests/package.md#dependencies)), so within a run the name of a package identifies it. It MUST validate the input against the input type of the process, and MUST NOT create the run when the input is not valid.

**I-RUN-2.** A run MUST use the pinned manifests and no others for its whole life. A reference that a pinned manifest makes is resolved through the pins: to the resolution whose `from` is the package of that manifest, whose `reference` is the reference as written, and whose kind is the kind its position requires. The **pin** of a resolution is its `kind`, `package`, `name`, `version` and `digest`. A run is never resolved again: a new release, or a channel that moves, does not change a run in progress.

**I-RUN-3.** A child run is not resolved anew: its pins are the resolutions of its parent's pins that its process reaches, unchanged ([C-APPLY-9](commands.md#child-runs)). A manifest *m* **reaches** every resolution whose `from` is the package of *m* and whose reference and kind are those of a reference that *m* makes, and everything that the manifest of such a resolution reaches; a process reaches what it reaches as a manifest. Because a resolution is keyed by the package that wrote the reference, a child resolves every reference exactly as its parent did, even where another package of the parent run writes the same reference and resolves it to another manifest.

**I-RUN-4.** On `run.started`: when the process has a state type, compute the initial state (I-RUN-5); then enter the start step of the process in the root scope instance.

**I-RUN-5.** The **initial state** of a run is the process's `initialState`, its expressions evaluated with the scope `input` alone. When an evaluation fails, emit `fail-run` with an error of type `expression-error` instead of entering the start step; when the value is not valid against the state type, `fail-run` with `state-invalid`.

## Entering a step

**I-ENTER-1.** To **enter** a step *s* in a scope instance *X*, the interpreter forms the activation of *s* in *X* ([E-ID-4](events.md#identifiers)) — the frames of *X*, then *s*, `#` and the visit — and emits the **entry** of the kind of *s*, as the chapter of the kind defines it. Every entry begins with `schedule-step` for attempt 1 with the activation and the kind.

**I-ENTER-2.** For a step that uses a skill, an agent or a process, `uses` is the pin of the resolution of its reference ([I-RUN-2](#run-start)), with the package of the process that declares the step as `from`. The input of the step is its `with` evaluated in *X*, or the empty object when the step has no `with`. When the evaluation fails, the entry is `schedule-step` with the kind and `uses` but without `input`, then `fail-step` for attempt 1 with an error of type `expression-error` ([I-ERROR-3](#failure-and-onerror)). When the input is not valid against the input type of the manifest it is given to, the entry is `schedule-step` with the `input`, then `fail-step` with `input-invalid`. In both cases `schedule-step` has no `invocation`, and nothing is delivered.

**I-ENTER-3.** For a step that has a `timeout` and whose kind has a step timeout ([I-TIMEOUT-1](#timeouts)), the entry includes `start-timer` for the timer `<activation>/timeout` with the timeout as its `duration`, right after `schedule-step`, unless the entry fails or completes the step at once, that is, unless the entry itself has the `fail-step` or the `complete-step` of the step: the entry of a map step over an empty list, for example, starts no timer ([I-MAP-1](steps/map.md)), while that of a parallel step always does, even when every branch ends in the same reaction.

## Routing

**I-ROUTE-1.** On an effective `step.completed` of an activation *A* of a step *s* in a scope instance *X*, where *s* is not an `end` step: emit `cancel-timer` for every running timer of *A*, in the order in which they were started; then enter the **target** in *X*. The target is the `next` of the event when it has one, which is the case for a branch step, and otherwise the `next` of *s*.

The completion of an `end` step ends its scope instance instead ([I-END-3](steps/end.md)), and a completion in a scope instance that is no longer running enters nothing ([I-SCOPE-3](#the-end-of-a-scope-instance)).

## The end of a scope instance

**I-SCOPE-1.** When a scope instance *X* **completes** with an output *o*:

- if *X* is the root scope instance: validate *o* against the output type of the process; when it is valid, emit `complete-run` with *o* as its `output`, and otherwise `fail-run` with an error of type `output-invalid`;
- if *X* is an item of a map activation: apply [I-MAP-3](steps/map.md);
- if *X* is a branch of a parallel activation: apply [I-PARALLEL-2](steps/parallel.md).

**I-SCOPE-2.** When a scope instance *X* **fails** with an error *e*:

- if *X* is the root scope instance: emit `fail-run` with *e*;
- if *X* is an item of a map activation: apply [I-MAP-4](steps/map.md);
- if *X* is a branch of a parallel activation: apply [I-PARALLEL-3](steps/parallel.md).

**I-SCOPE-3.** When the event is the `step.completed` or the `step.failed`, final or not, of an activation *A* whose scope instance is not running, or lies inside one that is not running ([I-STATE-3](#the-state-of-a-run)): emit `cancel-timer` for every running timer of *A*, in the order in which they were started, and nothing else. This rule takes the place of [I-ROUTE-1](#routing), [I-ERROR-1](#failure-and-onerror) with [retry](#retry), [I-END-3](steps/end.md) and [I-END-4](steps/end.md): no step is entered, no attempt is retried and no scope instance ends. [I-WAIT-8](steps/wait.md) still applies when the event has `state`: the state of the run did change, and an active wait elsewhere has to see it. The case arises when a branch or an item ends the step that holds it while the end of a step in another branch or item is still in the queue.

When the root scope instance ends, no activation of the run is active: its one active activation has just ended (I-STATE-3), and a map or parallel step ends only after its join.

## Failure and onError

**I-ERROR-1.** On an effective `step.failed` of the current attempt *n* of an activation *A* of a step *s* in a scope instance *X*, where *s* is not an `end` step: when the failure is retried ([I-RETRY-2](#retry)), apply [I-RETRY-3](#retry); the step's timeout timer keeps running. Otherwise the failure is **final**: emit `cancel-timer` for every running timer of *A*, in the order in which they were started, and *s*'s `onError` decides:

- when `onError` is a step identifier *t*: enter *t* in *X*. The expressions of *t* and of the steps after it read the failure as `steps.<s>.error` ([I-STATE-8](#the-state-of-a-run));
- when `onError` is a typed failure: evaluate its `message` and then its `payload` in *X*, where `steps.<s>.error` is the error of the step; *X* fails ([I-SCOPE-2](#the-end-of-a-scope-instance)) with the error whose `type` is the failure's `error`, with the `message`, within its bounds ([I-DECIDE-8](#the-contract)), and the `payload` when the failure has them. When an evaluation fails, *X* fails with an error of type `expression-error` instead;
- when *s* has no `onError`: *X* fails with the error of the step, unchanged.

The failure of an `end` step ends its scope instance instead ([I-END-4](steps/end.md)), and a failure in a scope instance that is no longer running is neither retried nor handled ([I-SCOPE-3](#the-end-of-a-scope-instance)).

**I-ERROR-2.** An activation that failed has no output. From its final failure on, `steps.<s>` is `{"error": …}` with the error of the step ([I-STATE-8](#the-state-of-a-run)), until another activation of *s* completes or fails.

**I-ERROR-3.** An error that the interpreter creates, of a core error type ([E-ERR-1](events.md#errors)), has only the member `type`, unless the rule that creates it gives it others: it has no `message`. An error of the type `expression-error` has in addition a `payload` whose only member is `code`, the code of the evaluation error ([the expression profile](../profiles/expression-cel.md#evaluation)), such as `{"type": "expression-error", "payload": {"code": "PGX305"}}`. The rules that give an error other members say so: a typed failure of `onError` or of an `end` step (I-ERROR-1, [I-END-2](steps/end.md)), and the errors of guardrails and approvals of an agent ([agent.md](steps/agent.md)). An error that an event brings, such as the `error` of a `step.failed` from an executor, is passed on unchanged.

## Retry

**I-RETRY-1.** The attempts of `skill` steps and of synchronous `subprocess` steps are retried, and so are the model calls of `agent` steps ([I-AGENT-5](steps/agent.md)). No other failure is retried.

**I-RETRY-2.** A failed attempt *n* with an error *e* is **retried** when all of these hold:

- the step has a `retry`, and *n* is less than its `maxAttempts`;
- the attempt was delivered: its `step.scheduled` has `invocation`, its child run was started, or, for a model call, the call was requested. An attempt that failed at its entry, because its input could not be evaluated or is not valid ([I-ENTER-2](#entering-a-step)), is never retried, because a second attempt would have the same input; nor is an attempt of a subprocess step whose child run would have too long an identifier ([I-SUB-1](steps/subprocess.md), [I-SUB-4](steps/subprocess.md)), because no child run was started;
- the failure was not recorded because the step's timeout passed ([I-TIMEOUT-2](#timeouts)), which bounds all the attempts together;
- the `retry` has no `retryOn`, or the type of *e* is one that `retryOn` lists.

A step without a `retry` makes one attempt.

**I-RETRY-3.** When attempt *n* is retried, emit `schedule-retry` for attempt *n* + 1 with the timer `<activation>/retry-<n+1>` and the delay *d*(*n*). With a `backoff` that has the `delay` *i*, the `multiplier` *m* and the `maxDelay` *x*, all in milliseconds, *d*(*n*) = min(*i* × *m*<sup>*n*−1</sup>, *x*): the product is computed exactly, the smaller of it and *x* is taken, and the result is rounded down to a whole number of milliseconds. *m* is 1 when the backoff gives none, and without a `maxDelay` *d*(*n*) is *i* × *m*<sup>*n*−1</sup>, rounded down in the same way. Without a `backoff`, *d*(*n*) is 0, and the next attempt follows at once.

**I-RETRY-4.** On an effective `timer.fired` of the timer `<activation>/retry-<k>` of an activation *A* of a skill or subprocess step: emit `schedule-step` for attempt *k* with the `kind`, `uses`, `input` and `invocation` of the first attempt; then, for a subprocess step, the `start-subprocess`, or the `fail-step`, of [I-SUB-4](steps/subprocess.md). The input is not evaluated again: every attempt sends the input of the first. The step's timeout timer keeps running across the attempts.

## Timeouts

**I-TIMEOUT-1.** The `timeout` of a step bounds the activation as a whole, from its entry to its result, across all its attempts and their retry delays. It applies to `skill`, `agent`, `map`, `parallel` and `wait` steps and to synchronous `subprocess` steps; a detached subprocess step starts its child in its entry and has nothing left to bound. The `timeout` of a `human` step is the timeout of its task, which `onTimeout` handles ([I-HUMAN-3](steps/human.md)), and not a step timeout. The timer of a step timeout is `<activation>/timeout`.

**I-TIMEOUT-2.** On an effective `timer.fired` of the timer `<activation>/timeout` of an active activation *A*: emit what the chapter of the kind lists — [I-SKILL-4](steps/skill.md), [I-AGENT-10](steps/agent.md), [I-MAP-6](steps/map.md), [I-PARALLEL-5](steps/parallel.md), [I-SUB-5](steps/subprocess.md), [I-WAIT-9](steps/wait.md) — and then `fail-step` for the current attempt of *A* with an error of type `timeout`. When *A* is waiting for a retry, the kind's commands are `cancel-timer` for the retry timer, and the failure is recorded for its last attempt. The engine stops what still executes ([C-APPLY-6](commands.md#applying-commands)). The failure is not retried ([I-RETRY-2](#retry)) and is handled by `onError` like any other ([I-ERROR-1](#failure-and-onerror)).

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

An activation that has ended is not cancelled, even when the reaction to its end is still in the queue; its timers are cancelled by [I-SCOPE-3](#the-end-of-a-scope-instance).

An agent activation's outstanding model calls, tool calls and approvals end with it; the engine abandons them ([C-APPLY-6](commands.md#applying-commands)).

**I-CANCEL-2.** On an effective `run.cancel-requested`: Cancel every active activation of the root scope instance with the reason `run-cancelled`; then emit `cancel-run`, with the `reason` of the request when it has one.

**I-CANCEL-3.** A detached child run is independent of its parent: it is not cancelled when its parent is cancelled or ends.

## The end of a run

**I-FINAL-1.** A run ends with exactly one of `complete-run`, `fail-run` and `cancel-run`. The interpreter emits `complete-run` and `fail-run` only by [I-SCOPE-1](#the-end-of-a-scope-instance), [I-SCOPE-2](#the-end-of-a-scope-instance), [I-REACT-5](#reactions) and [I-REACT-6](#reactions), and `cancel-run` only by [I-CANCEL-2](#cancellation). After a final event the interpreter emits nothing ([I-REACT-1](#reactions), [I-REACT-4](#reactions)).

## Which rules an event triggers

The rules that an event triggers are applied in this order. An event that the table does not list, or lists with "—", triggers no rule.

| Event | Rules, in order |
| --- | --- |
| `run.started` | [I-RUN-4](#run-start) |
| `run.cancel-requested` | [I-CANCEL-2](#cancellation) |
| `step.completed` | [I-SCOPE-3](#the-end-of-a-scope-instance) when its scope instance, or one that encloses it, is not running; otherwise [I-END-3](steps/end.md) for an `end` step, [I-ROUTE-1](#routing) for every other kind; then, in every case, when it has `state`, [I-WAIT-8](steps/wait.md) |
| `step.failed` | [I-SCOPE-3](#the-end-of-a-scope-instance) when its scope instance, or one that encloses it, is not running; otherwise [I-END-4](steps/end.md) for an `end` step, [I-ERROR-1](#failure-and-onerror) for every other kind |
| `timer.fired` of `…/timeout` | [I-TIMEOUT-2](#timeouts) with the timeout rule of the kind |
| `timer.fired` of `…/retry-<n>` | [I-RETRY-4](#retry) |
| `timer.fired` of `…/model-<t>/retry-<n>` | [I-AGENT-6](steps/agent.md) |
| `timer.fired` of `…/wait` | [I-WAIT-3](steps/wait.md) |
| `timer.fired` of `…/deadline-<level>` | [I-HUMAN-3](steps/human.md) |
| `timer.fired` of `…/due` | [I-HUMAN-7](steps/human.md) |
| `signal.received` | [I-WAIT-6](steps/wait.md) |
| `human-task.answered` | [I-HUMAN-2](steps/human.md) |
| `agent.model-call-completed` | [I-AGENT-3](steps/agent.md) |
| `agent.model-call-failed` | [I-AGENT-5](steps/agent.md) |
| `agent.tool-call-completed`, `agent.tool-call-failed` recorded from outside | [I-AGENT-8](steps/agent.md) |
| `agent.guardrail-completed` | [I-AGENT-15](steps/agent.md) |
| `agent.guardrail-failed` | [I-AGENT-16](steps/agent.md) |
| `agent.approval-granted` | [I-AGENT-7](steps/agent.md) |
| `agent.approval-denied` | [I-AGENT-8](steps/agent.md) |
| `subprocess.completed` | [I-SUB-2](steps/subprocess.md) |
| `subprocess.failed` | [I-SUB-3](steps/subprocess.md) |
| every other event | — |

## The members of manifests the rules read

The rules read these members of manifests, as the chapters on [processes](../docs/manifests/process.md) and [agents](../docs/manifests/agent.md) define them.

| Of | Members |
| --- | --- |
| a process | `input`, `output` and `state`, its types; `initialState`; `errors`; `start`; `steps` |
| every step | `kind`; `next`, for every kind except `branch` and `end` |
| a `skill`, `agent` or `subprocess` step | `uses`; `with` |
| a `skill`, `agent` or `subprocess` step | `retry`: `maxAttempts`, `backoff` with `delay`, `multiplier` and `maxDelay`, and `retryOn` |
| a step with a step policy | `timeout`; `onError`, a step identifier or a typed failure with `error`, `message` and `payload` |
| a `branch` step | `cases`, each with `when` and `next`; `default` |
| a `map` step | `items`; `as`; `concurrency`, a positive integer or `unbounded`; `body`, a graph with `start` and `steps` |
| a `parallel` step | `branches`, from a branch name to a graph with `start` and `steps`; `join`, `all` or `first` |
| a `subprocess` step | `mode`, `sync` or `detached` |
| a `wait` step | `until`, discriminated by `type`: `duration` with `duration`, `timestamp` with `timestamp`, `signal` with `signal` and `payload`, `condition` with `condition` |
| a `human` step | `title`; `instructions`; `form`; `assignees`; `dueIn`; `timeout`; `onTimeout`, discriminated by `action`: `fail`, `escalate` with `assignees` and `timeout`, `complete` with `answer` |
| a `set` step | `assign` |
| an `end` step | `output`, or `fail`, a typed failure |
| a skill | `input`, `output`, `effects` |
| an agent | `input`, `output`, `instructions`, `skills`; `policy` with `maxTurns`, `budget` with `cost` and `tokens`, `approvals`, each with an `effect`, and `guardrails`, each with `uses` and `check` |

## Choices made

The questions below were left open by the chapters this one builds on. Each entry gives the choice and the reason for it.

1. **One reaction per external event, run to its end.** The interpreter reacts to the last event when it is external, and to everything its own commands record, within one call ([I-REACT-2](#reactions)); the engine serialises external events ([E-ORD-2](events.md#ordering)). Every reaction then reads a state that no later fact has changed, the order of the history is the order of the decisions, and a conformance case can give one external event and expect every command it leads to.
2. **Every decision is a command, and every command records one event.** Completing a branch or set step, the joins of map and parallel steps and the end of the run are commands like delivering an invocation ([commands.md](commands.md#what-a-command-is)). The history alone then explains every step a run took, and there is one mechanism instead of two.
3. **`cause` on commands and on the events they record.** It says which event each decision reacts to, and it distinguishes the events the interpreter decided from the external ones, which [I-REACT-1](#reactions) relies on.
4. **The idempotency key leaves out the attempt** ([E-KEY-2](events.md#the-idempotency-key)). A retry follows a failure whose effect is unknown, so it must be recognisable as the same operation; the attempt is delivered beside the key for a skill that wants to tell attempts apart.
5. **Child runs have identifiers the interpreter computes** ([E-ID-2](events.md#identifiers)). A detached subprocess step can then complete with the identifier of its child in the same reaction, without a round trip to the engine.
6. **One timer for the step timeout** ([I-TIMEOUT-1](#timeouts)). The process chapter counts the timeout across all attempts, so the timer starts at the entry and keeps running through retries; a failure it causes is final.
7. **What is retried** ([I-RETRY-1](#retry)). Attempts of skill and synchronous subprocess steps, and the model calls of agent steps; an agent step is never retried as a whole, so that a retry does not repeat completed tool calls. A failed tool call is given to the model as its result, and the model decides what to do about it.
8. **An attempt that failed at its entry is not retried** ([I-RETRY-2](#retry)). Without `retryOn` every failure is retried, but an input that cannot be evaluated or is not valid would be the same in every attempt, since a retry sends the input of the first.
9. **A deterministic backoff without jitter** ([I-RETRY-3](#retry)). The interpreter cannot draw random numbers. Jitter, if it is added later, can be chosen by the engine and recorded in `step.retry-scheduled`.
10. **A retry sends the input of the first attempt** ([I-RETRY-4](#retry)). The state can change between attempts, through other branches; a retry that sent another input would not be the same operation that its idempotency key names.
11. **Who validates what.** The interpreter validates every input it evaluates and every output it receives as data — the output of a model, of a run — because it can do so purely; the engine validates the outputs of skills, the verdicts of guardrails and the answers of people before it records them ([E-HIST-8](events.md#the-history)), so that an invalid result is reported where it arises.
12. **Signals wait to be consumed** ([I-WAIT-5](steps/wait.md)). A signal that arrives before the run reaches its wait step stays available, and each signal is consumed by at most one wait step, the earliest scheduled. A signal whose payload does not have a wait's payload type is not consumed by that wait.
13. **Condition waits are re-evaluated when the state changes** ([I-WAIT-8](steps/wait.md)), as the process chapter says: after each `step.completed` with a `state`. There is no detection of a condition that can never become true; the step's timeout bounds the wait.
14. **`end` and `onError` inside a sub-graph end the item or the branch, not the run.** The failure reaches the run through the map or parallel step, which fails with that failure unchanged and can handle it with its own `onError`.
15. **Joins.** A map step fails at its first failed item and cancels the items still running; a parallel step joins with `all` or `first`. `first` completes with the first branch that completes and cancels the others, and fails only when every branch has failed, with the failure of the last. A join that collects failures beside outputs (`all-settled`) and one that completes with the first branch to end either way are possible additions.
16. **One escalation of a task.** `onTimeout: escalate` reassigns the task once, with its own timeout; the escalation replaces the assignees and clears the claim, and when its timeout passes the step fails with `timeout`. The due time only marks the task overdue.
17. **Cancellation is immediate** ([I-CANCEL-2](#cancellation)). The run is cancelled in the reaction to the request; the engine stops executors as far as it can, and results that arrive later have no effect. A detached child is not cancelled with its parent, because it was started not to depend on it.
18. **A loop limit of 1000 entries of one step in one call** ([I-REACT-5](#reactions)). A loop through steps that wait for nothing would make a reaction endless. The limit counts within one call only, so a loop that waits for something in each round is not limited.
19. **The initial state is computed in the reaction to `run.started`** ([I-RUN-5](#run-start)), from `initialState` and the input, so that every engine computes the same state; a failure of that computation fails the run before its first step.
20. **A set step assigns members of the state, all at once** ([I-SET-1](steps/set.md)). Every expression reads the state before the step, so the order in which the assignments are written does not matter. An assignment whose value is absent changes nothing, by the rule that a manifest member with an absent value is as if it had not been written.
21. **The turns and the budget of an agent** ([I-AGENT-13](steps/agent.md)). A turn is one model call. A response that asks for tools in the last turn the policy allows fails the step at once, because the results of those tools could never reach the model. The budget is checked before every model call, retries included, against the sums of the calls so far, so a call can take the run beyond its limit and the limit stops the next one, as the agent chapter says.
22. **A tool the agent may not call, arguments that are not valid, and a refused approval of a tool call are reported to the model** ([I-AGENT-4](steps/agent.md), [I-AGENT-8](steps/agent.md)), as errors in place of the result. A model that misnames a tool can then correct itself, and the agent chapter says only that a refused call is not made. A refused approval of a guardrail fails the step with `approval-denied`, because a check that cannot run must not be skipped.
23. **Guardrails are calls of the agent step** ([I-AGENT-14](steps/agent.md)). They are recorded like tool calls, in the order of the policy, one at a time; they are not retried, and a guardrail that fails without a verdict fails the step, so that no check is skipped.
24. **The interpreter does not compute digests** ([I-DECIDE-5](#the-contract)). It finds pinned manifests by kind, package, name and version, and the engine guarantees that they are the pinned content.
25. **Payloads that are not kept in full** stay available to the interpreter until the run ends and are never exposed beyond it ([E-RED-2](events.md#payloads-secrets-and-redaction)). A run in progress cannot be continued without them. Once reduced, a value keeps its place as `null`, with what was kept of it in `redacted` ([E-RED-3](events.md#payloads-secrets-and-redaction)), so that a retained history is valid against the same schemas as a live one.
26. **Identifiers have bounds, and a run that outgrows them fails** ([E-ID-10](events.md#identifiers), [I-REACT-6](#reactions)). Every engine stores and indexes activations, timers and keys, and a bound they all share keeps a run portable between them. A process whose first visit of a step cannot be identified is rejected before it runs ([PGV118](../docs/validation.md#pgv118)); a run that outgrows the bounds only through later visits, items or turns fails with `limit-exceeded`, as a runaway loop fails with `loop-limit-exceeded`, instead of emitting a command that no engine could record.
27. **A branch or an item ends when its end is reacted to** ([I-STATE-3](#the-state-of-a-run), [I-SCOPE-3](#the-end-of-a-scope-instance)). Several branches can reach their end within one reaction, and the events of these ends wait in the queue together. The alternative, counting a branch as ended from the moment its last event is emitted, would let a join see ends that no rule has handled yet: with `first`, the branch that wins would be joined beside others that count as completed too, and when every branch fails, the step would take the failure that is reacted to first and not that of the last branch to fail. Ending with the reaction gives the ends the order of the queue, which is the order of the history, and at the join every branch or item counts as exactly one of completed, failed and cancelled. The end of a step in a branch or item that was cancelled meanwhile then has nothing to lead to, but its timers still have to stop and a state it recorded still holds.
28. **Texts are fitted to their bounds** ([I-DECIDE-8](#the-contract)). The length of an evaluated text is known only during the run, and a command outside its schema could not be recorded. A message or the text of a task is for a human reader, so a shortened one is better than a failure that replaces the one the author wrote.
