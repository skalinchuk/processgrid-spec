# The `subprocess` step

A `subprocess` step starts a run of another process, its **child run**. A synchronous step (`sync`, the default) waits for the child run and completes with its output, or fails with its typed failure; a detached step (`detached`) completes as soon as the child run is started, with its identifier. The step reads `uses`, `with`, `mode`, `next`, `retry`, `timeout` and `onError`, as [`subprocess`](../../docs/manifests/process.md#subprocess) defines them.

This chapter is normative and uses the BCP 14 key words as described in [the interpreter's contract](../interpreter.md). In the rules, *A* is an activation of the step and *n* an attempt.

## Entry

**I-SUB-1.** To enter the step: evaluate the input ([I-ENTER-2](../interpreter.md#entering-a-step)) and validate it against the input type of the pinned process. When the input is valid, let *c* be the identifier of the child run ([E-ID-2](../events.md#identifiers)): the run's identifier, `~`, and one more than the number of `subprocess.started` events in the current state. Emit:

- for `sync`: `schedule-step` for attempt 1 with the kind `subprocess`, `uses` the pinned process and the `input`; then, when the step has a timeout, `start-timer` for `<A>/timeout`; then `start-subprocess` for attempt 1 with the pinned process, the mode `sync`, the `runId` *c* and the input;
- for `detached`: `schedule-step` as above; `start-subprocess` with the mode `detached`; then `complete-step` for attempt 1 with the output `{"runId": c}`.

When the input cannot be evaluated or is not valid, emit what I-ENTER-2 gives. When *c* would be longer than 128 characters, emit `schedule-step`, then `fail-step` for attempt 1 with an error of type `execution-failed`.

## Reactions

**I-SUB-2.** On an effective `subprocess.completed` for attempt *n*: emit `complete-step` for attempt *n* with the output of the child run.

**I-SUB-3.** On an effective `subprocess.failed` for attempt *n* with an error *e*: emit `fail-step` for attempt *n* with *e*, the typed failure of the child run. The failure is then retried or handled by [I-ERROR-1](../interpreter.md#failure-and-onerror).

**I-SUB-4.** When attempt *k* of a synchronous step begins after a retry ([I-RETRY-4](../interpreter.md#retry)), its `start-subprocess` has the attempt *k*, the input of the first attempt and a new child identifier computed as in I-SUB-1. Each attempt is a new child run.

**I-SUB-5.** On an effective `timer.fired` of `<A>/timeout`: when the child run of the current attempt is running, emit `cancel-subprocess` for it; when *A* is waiting for a retry, emit `cancel-timer` for its retry timer. [I-TIMEOUT-2](../interpreter.md#timeouts) then emits `fail-step` with `timeout`.

**I-SUB-6.** A detached step starts its child in its entry, so its `retry` and `timeout`, which apply to starting the child only, have nothing to act on. A `subprocess.failed` that the engine records for a detached child after the step completed is stale.

## Output

The output of a synchronous step is the output of its child run; that of a detached step is `{"runId": …}`, the identifier of the child run.
