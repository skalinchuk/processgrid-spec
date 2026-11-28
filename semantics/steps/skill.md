# The `skill` step

A `skill` step invokes one skill with an input and completes with its output. It is the step that acts on the world: the engine delivers the invocation to an executor, which runs the skill and reports the result. The step reads `uses`, `with`, `next`, `retry`, `timeout` and `onError`, as [`skill`](../../docs/manifests/process.md#skill) defines them ([members](../interpreter.md#the-members-of-manifests-the-rules-read)).

This chapter is normative and uses the BCP 14 key words as described in [the interpreter's contract](../interpreter.md). "Emit" binds the interpreter to exactly the commands listed, in the order listed. In the rules, *A* is an activation of the step, *X* its scope instance and *n* an attempt.

## Entry

**I-SKILL-1.** To enter the step: evaluate the input ([I-ENTER-2](../interpreter.md#entering-a-step)). When it is valid against the input type of the pinned skill, emit `schedule-step` for attempt 1 with the kind `skill`, `uses` the pinned skill, the `input`, and `invocation` with the idempotency key `<run>/<A>` ([E-KEY-1](../events.md#the-idempotency-key)); then, when the step has a timeout, `start-timer` for `<A>/timeout` ([I-ENTER-3](../interpreter.md#entering-a-step)). When the input cannot be evaluated or is not valid, emit what I-ENTER-2 gives.

Applying `schedule-step` with `invocation` delivers the invocation ([C-APPLY-7](../commands.md#delivering-and-keeping-invocations)).

## Reactions

**I-SKILL-2.** On `step.started`: emit nothing.

**I-SKILL-3.** On the executor's `step.completed` or `step.failed` for the current attempt: the general rules apply — [I-ROUTE-1](../interpreter.md#routing) for a completion, [I-ERROR-1](../interpreter.md#failure-and-onerror) with [retry](../interpreter.md#retry) for a failure.

**I-SKILL-4.** On an effective `timer.fired` of `<A>/timeout`: when *A* is waiting for a retry, emit `cancel-timer` for its retry timer; then [I-TIMEOUT-2](../interpreter.md#timeouts) emits `fail-step` with `timeout`. The engine stops an attempt that still executes; a result that the executor reports afterwards is stale.

**I-SKILL-5.** On an effective `timer.fired` of `<A>/retry-<k>`: [I-RETRY-4](../interpreter.md#retry) applies; the new attempt is delivered with the same input and the same idempotency key.

## Output

The output of the step is the output the executor reported, which the engine has validated against the output type of the skill ([E-HIST-8](../events.md#the-history)). The timeout timer keeps running across the attempts and is cancelled when the step completes or fails finally.

## Example

The history of a run whose first step `weigh` uses `weigh-sample` with a timeout of `5m` and `retry` with `maxAttempts: 3` and a `backoff` `delay` of `2s`, after the first attempt failed with `unavailable`:

```text
1  run.started
2  step.scheduled        weigh#1 attempt 1, invocation run-5b2e9c/weigh#1       cause 1
3  timer.started         weigh#1/timeout                                         cause 1
4  step.failed           weigh#1 attempt 1, unavailable                          (executor)
5  step.retry-scheduled  weigh#1 attempt 2, delay 2000, weigh#1/retry-2          cause 4
6  timer.fired           weigh#1/retry-2
7  step.scheduled        weigh#1 attempt 2, invocation run-5b2e9c/weigh#1       cause 6
```
